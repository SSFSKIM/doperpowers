# devcloud pool, phase 1: the parts, the record and the wire

The contract between the coordinator, the runner and the client, under
`2026-12-27-devcloud-pool-design.md` (the **pool spec**; its §3 rules are what this makes concrete). What is written as a
table, a JSON shape, a file name on a worker's disk or a rule binds, since three programs built apart meet there and workers
run older copies than the coordinator. The rest is advice.

## Parts

All of it is standard-library Python under `devcloud/pool/`, one package each, 3.10 or later on workers (Ubuntu 22.04).

| Part | Where it runs | Is |
|---|---|---|
| `coord/` | the coordinator's machine, a systemd service | an HTTP server over one SQLite file, bare git repositories and log files. `store.py` holds every state change as one transaction; `plan.py` is a pure function; `server.py` only translates |
| `runner/` | each worker, as the machine's ordinary user, a user service with lingering on; a plain process where there is no systemd | takes grants, prepares, launches, measures, reports, keeps workspaces and outputs |
| `runner/supervise.py` | each attempt, in the attempt's own unit | runs the command, outlives the runner, commits the end |
| `client/` | the Macs (`devcloud run …`) | the commands |
| `wire.py` | all | names, shapes and version shared by the three |

The runner and its jobs are the same user on purpose: jobs use the toolchains and caches already in that home, nothing needs root,
and a job that reads the runner's token can only speak for that machine (pool spec §7).

## Transport

HTTP/1.1 with JSON over the tailnet. Every request carries `Authorization: Bearer <token>` and `X-Devcloud-Wire: 1`. Two kinds of
token, only their SHA-256 in the record: a **client** token per Mac and a **runner** token per machine; a runner's reaches only the
`/v1/runner/` paths and only its own machine. Errors are `{"error": "<sentence>", "code": "<word>"}` with a 4xx or 5xx. A field a
reader doesn't know is ignored; a wire version it doesn't know is refused with the version it wants.

### Client

| Request | Answer |
|---|---|
| `POST /v1/jobs` — body: one line of JSON (`Submission`), then the pack's bytes | `{"id": 412}`; `409 {"code": "need-source", "have": [<commit>…]}` when objects are missing: `have` is what the coordinator holds of that project, newest first; `413 {"code": "no-room"}` when its disk has no room for it (2 GB stay free) |
| `GET /v1/jobs?state=&project=&limit=`, `GET /v1/jobs/<id>` | `Job` objects |
| `GET /v1/jobs/<id>/log?from=<byte>&wait=<s>` | the bytes from there, with `X-Next: <byte>`, `X-State: <state>` and, once final, `X-End: <json>`. Held up to `wait` seconds while nothing is new. Before the job runs, `X-Reason` says why it waits |
| `POST /v1/jobs/<id>/cancel` | the `Job` |
| `POST /v1/jobs/<id>/ticket` `{"path": …}` | `{"url": …, "ticket": …}` for one output on its worker |
| `GET /v1/top`, `GET /v1/machines` | the pool as it stands; `machines` in short |
| `GET /v1/hosts` | the machines that agents live on, which are the VM driver's: `[{"name", "account", "type", "place", "spot", "is": "on"\|"off", "since", "made", "expires", "owner", "price"}]` |
| `POST /v1/machines`, `POST /v1/machines/<name>` | add; change `projects`, `permissions`, `state` (`open`, `draining`; `out`: taken out for a time; `gone`: not there any more, no place for a job, refused while one is open there) |
| `POST /v1/first` `{"project", "seconds", "why", "by"}` | the window, or `409` naming the one in force, who has it and until when |
| `POST /v1/first` `{"jobs": [<job>…], "why", "by"}` | the same with `jobs` as they will go: each right after what it still waits for (`after`, `in`); one put first earlier keeps its turn. `409` if all have ended |
| `POST /v1/projects` `{"project", "pool_toml": <text or null>}` | what stands in for `devenv/pool.toml` in that project's checkouts that have none; a `Grant` carries it as `pool_toml` |
| `GET /v1/backup` | the record as one SQLite file, its name in `X-Copy` |
| `POST /v1/backup/changes`, body: the 16-byte BLAKE2b digests of the 64 KB blocks of the copy one has | zlib-compressed, for each block that is another now: its number and length (4 bytes each, big-endian) and its bytes; `X-Copy`, the size of the whole in `X-Size` and its BLAKE2b digest in `X-Whole` |
| `POST /v1/backup` `{"copy": <X-Copy>}` | that copy is safe on the asker's disk |

`Submission`:

    {"key": "<128 random bits, hex>", "project": "owner/repo", "worktree": "<name>", "commit": "<sha>", "base": "<HEAD's sha>",
     "dirty": true, "command": "<shell line>", "cwd": "<path below the checkout>", "name": "<text>", "by": "<session>",
     "needs": {"cores": 8, "gb": 16, "gpu": false, "gpu_gb": null, "alone": false, "risky": false, "os": "linux"},
     "limit_s": null, "background": false, "once": false, "on": null, "after": [{"job": 412, "path": "build/bin"}], "in": null,
     "out": ["build/report"], "env": {"NAME": "value"}}

A figure not given is null: the coordinator fills it from history and the job's record says so. The same `key` always answers with
the job it first made, and with `409 key-reused` if the rest differs.

What a submission and a stream may count on:

- `POST /v1/jobs` answers the whole `Job`. An empty pack is a question, not an error: `need-source` with `have`, `[]` for a new project. A key known
  already is answered with its job before the source is looked at; `key-reused` carries its `id`.
- `X-Reason` is the `Reason` as one line of ASCII JSON, and `X-Machine` names the machine once granted, `X-Doing` is the attempt's `doing` as a JSON string. `GET …/log` takes `state=<the X-State last seen>`
  too, and an answer held open is sent at once when the state, the reason, the machine or `doing` is another one.
- With `in`, the workspace stays as its job left it and the submission's source state is not applied. An input of `after` lands at the same
  path below the checkout's root; `cwd` and `out` count from there too.
- Connections are kept alive. A body is read to its end, or the connection closed, before an error is answered.
- `after` with `"path": null` is the order alone, without a copy. An `after` with a path and `in` together are refused:
  a continuation takes the workspace as it is. `limit_s` is a finite positive number or null.

Answers the client reads:

    Job      {"id", "state", "unknown": <bool>, "project", "worktree", "commit", "dirty", "name", "command", "by", "asked": <needs as submitted>,
              "needs": <needs as used>, "limit_s", "background", "once", "first": <bool>, "on", "after", "in", "out",
              "submitted", "attempt", "machine", "granted", "began", "ended", "doing", "use", "end": End or null, "why": <of cancelled and lost>,
              "workspace": {"id", "fresh", "from", "copied_gb"} or null, "outputs": [<path>…],
              "reason": Reason or null, "estimate": {"start", "end"} or null, "rerun_of_unknown_end": <bool>}
    Machine  {"name", "state", "heard": <unix>, "reachable": <bool>, "projects": [...] or "all" , "permissions": {"start", "stop", "delete"}, "ssh",
              "facts", "now", "running": [<job>…], "granted": [<job>…]}
    top      {"now", "generation", "recover": {"waiting_for": [<machine>…]} or null, "machines": [Machine…],
              "jobs": [Job… not final, in the order they are served], "first": [{"project", "until", "why", "by"}…],
              "first_jobs": [{"job", "turn", "at", "why", "by"}… not ended], "recent": [Job… the last 10 ended]}

`POST /v1/machines` `{"name", "ssh", "projects", "permissions", "owner"}` answers `{"token": <the runner's, shown once>}`; for a name that exists it
changes the rest and gives a new token with `"renew": true`, unless `"holds"` is the SHA-256 of the token it has: so a machine is told
the new address of a restored record without a new token, which recovery forbids. Renewal forgets the old store. It is refused (`409 machine-in-use`)
while a grant is open, a recovery report is due or the machine was heard in the last 45 s, except for a machine declared lost
or one already `out` with nothing open or due.

`POST /v1/machines/<name>/login` `{"key": <the host's ed25519 public key>}` answers `{"certificate", "user", "address", "host_key"}`: the key signed by
the coordinator for an hour and for `<name>/<store id>` as principal, and where to use it and what to expect there. `409 no-login` for a machine whose
runner reports no `login`.

A ticket's `url` is `<serve>/out/<job>-<attempt>/<path>`, fetched with the header `X-Ticket`: a file as its bytes with `X-Mode`, a
directory as a tar stream with names relative to it; with `Accept-Encoding: zstd` both may come compressed (`Content-Encoding`). For a
path that was not kept but may still be, `ticket` answers `202 {"code": "keeping"}` and asks the runner to keep it; ask again. For one that cannot be
had, `410` with the reason.

### Runner

The runner holds one `wait` open and posts a `report` whenever something of its own changed, and at least every 5 s.

| Request | Meaning |
|---|---|
| `POST /v1/runner/report` (`Report`) | `{"generation": 7, "acked": [[412, 1]], "gaps": [{"job", "attempt", "at": <byte>}]}`: attempts done with, and logs to be sent again from a byte |
| `POST /v1/runner/wait` `{"incarnation", "seen": <n>, "wait": 25}` | `{"generation": 7, "n": <n>, "grants": [Grant…], "stop": [[411, 1]…], "keep": [{"job", "attempt", "path"}…], "reserved": ["<workspace>"…], "login_ca": "<public key>" or null}`. The whole list as it stands, sent at once when it is not the one `seen`: nothing depends on a message having arrived |
| `POST /v1/runner/source` `{"project", "commit", "have": [<commit>…]}` | a pack; `503 {"code": "no-room"}` while the coordinator's disk has no room to make it. A runner that closes the connection ends the work on it |
| `POST /v1/runner/log?job=&attempt=&at=<byte>` + bytes | `{"at": <next byte>}`; bytes the coordinator has already are dropped, a gap is refused with where it stands |

A log gap is `409 {"code": "gap", "at": <byte>}`. An end is in `acked` only once the coordinator has committed it **and** has the log up to
its `log_bytes`; the job is `finished` from the commit on.

`Grant`: `{"job", "attempt", "generation", "incarnation", "submission": Submission with every figure filled, "workspace": "<id or null>",
"gpu": <index or null>, "reserve_gb": <what is kept for it; absent: its limit>, "reserve_gpu_gb": <of a card's memory; absent: all it asked for>, "again": <whether it may be started once more>, "elsewhere": <likewise, and another machine could have taken it>, "inputs": [{"job", "attempt", "path", "url", "ticket"}],
"cache": {"url", "token"} where there is a store of compiled files}`.
In a grant, `submission.in` names the job on the workspace; if it differs, `submission.asked_in` carries the id submitted.

`Report`:

    {"incarnation": "<boot id>/<store id>", "seq": 1041, "full": true, "generation": 7,
     "facts": {"os": "linux", "arch": "x86_64", "cores": 16, "gb": 62.7, "reserve_gb": 4, "disk_gb": 300, "leaves": true, "reserves": true, "gpu_reserves": true, "gpu_room": 0.5, "serve": "http://<address>:<port>", "login": {"user", "host_key"} or null, "cloud": {"name": "google", "network": "…", "zone": "…"} or null, "gpus": [{"index": 0, "name": "…", "gb": 24}]},
     "now": {"open": true, "why": "", "busy_cores": 9.1, "pool_cores": 6.0, "free_gb": 31.0, "disk_free_gb": 54, "gpus": [{"index": 0, "use": 0.2, "used_gb": 5.1, "pool_gb": 4.0}],
             "disk_wanted_gb": 30, "disk_coming_gb": 12.5, "people": 1, "ruled": false, "aside_cores": 3.5, "sent_gb": 812.4},
     "workspaces": [{"id": "ws7", "project": "…", "worktree": "…", "commit": "…", "job": 412, "attempt": 1, "busy": false}],
     "attempts": [{"job": 412, "attempt": 1, "state": "preparing|running|ended|refused", "doing": "copying build/bin", "began": <unix>,
                   "use": {"cores": 5.2, "gb": 9.0, "gpu": 0.2, "gpu_gb": 3.1, "short": 0.04, "kept_gb": 11.5, "kept_gpu_gb": 3.0}, "why": "", "job_fault": false, "end": End or null, "outputs": ["build/report"], "not_kept": {"build/bin": "<why>"}, "outputs_gb": {"build/report": 0.2},
                   "log_bytes": 5120, "workspace": {"id": "ws7", "fresh": false, "from": 398, "copied_gb": 1.2}, "grant": Grant (full reports only)}]}

`disk_coming_gb`: what the jobs there will probably still take of the disk, by what the last of their names took there, else their project's
(a new checkout apart from a used one). No job is sent where less than half of `disk_wanted_gb` is free, or less than a quarter beyond that.
`cloud`: where the machine is in a cloud that bills for each GB that leaves it, by its own metadata; `sent_gb` is what has left it since it started.
`ruled`: it is closed by its own `rule` or queue lock, and not for want of disk. `pool_cores` is what foreground jobs use and `aside_cores` what background jobs do. `use.short` is the part of the last ten seconds in which
a thread of the job waited for a processor (absent where the kernel doesn't tell): above 0.3 its use says less than it needs. `use.kept_gb` is the memory kept for the job now: the grant's, or less, settled once, for a job that had
run for a while: a background one for three minutes, then half as much again as its peak until then; any other for eight, then twice
its peak and 2 GB. A grant that keeps the whole limit is never lessened.

`End`: `{"exit": 0 | null, "signal": null, "why": "exit|cancelled|memory|room|machine-memory|disk|disk-room|still|limit|gpu-fault|interrupted", "began", "ended", "peak_gb", "cpu_s",
"gpu_gb", "gpu_s", "gpu_off_s", "gpu_short", "disk_gb", "log_bytes"}`. `gpu_s` is how much of the card's time the job used, `gpu_off_s` how long it ran with none of its programs
on the card (both null without a card, absent from an older runner). `memory` means over its own limit, `room` over a lower bound its runner drew, or that it failed after its own output said that it got no
memory, while the card had for a time less left (`gpu_short`) than it could still take of its claim, and its grant said `again` (such a job is run again),
`machine-memory` that the machine had none left while
the job kept to it. `disk` and `disk-room` end the job that took the most of a disk that was all but full (under a sixth of `disk_wanted_gb`, at least 5 GB, with nothing left to
delete): for good where it took more than 25 GB (`disk_gb`), else to run again. `interrupted` means the machine restarted or the supervisor died: the command is over and its status is not known.

`seq` rises for the life of the runner's store, across boots and restarts. A report not newer than the last one taken is
answered and otherwise ignored. A different store id without renewal is refused (`409 machine-changed`).
`generation` is the highest the runner has stored. A runner that learns of a higher one in any answer stores it, synced,
refuses every attempt it holds of a lower generation that is not launched, and then sends a full report.

`full` reports list every attempt in the runner's store that is not acknowledged and every one of the last 7 days, and are what
`recover` waits for. The first report of an incarnation, and the first after a new generation, is full.

Expired outputs move from `outputs` to `not_kept`. For a `keep` whose attempt it no longer knows, the runner reports just
`{"job", "attempt", "not_kept": {<path>: <reason>}}`, not an end. Either makes the ticket `410` and ends a waiting consumer as `lost`.

## The grant's life, exactly

1. The coordinator commits (job, attempt, machine, incarnation, generation) and state `granted`; only then does `wait` carry it. It
   stays in `wait`'s list until a report names the attempt.
2. The runner takes a grant only if its generation is not lower than the highest it has stored, its incarnation is the runner's own,
   and it has no record of (job, attempt). It writes the record (`attempts/<job>-<attempt>/grant.json`, state `preparing`), synced
   to disk, before any work. Otherwise it writes a `refused` record, synced, and reports it.
3. The final check comes after preparing and before launching: the machine's own rule, memory, disk, the GPU's room. A no is a
   `refused` with the reason in words.
4. Launching is starting `supervise.py` for the attempt's directory. **The supervisor makes `began` by linking a file it has synced and locked, which
   succeeds once, holds the lock for its life, and runs the command only if it was the one to make it** (a lock on `claim` keeps a refusal
   and `began` apart). So launching may be repeated after any crash.
5. The supervisor commits `end.json` (written aside, synced, renamed, directory synced), then ends what is left of the job's processes.
   `began` without `end.json` and with its lock free is `interrupted`.
6. The runner reports the end until it is in `acked`, and keeps the record 7 days after.

A **stop** (cancel, or withdrawal of an unseen grant from an old generation) reaches the runner by name. No record of it: it writes `refused`. Preparing: it stops and
writes `refused`. Running: the supervisor is told, ends the processes, and commits `cancelled`. The coordinator calls the
attempt over only on the report of that. Recovery never withdraws a reported `preparing`: the supervisor may already have begun.
While the runner is still ending a command's processes it reports `running`, not an end.

The coordinator moves a `granted` job back to `queued` when a report shows the attempt `refused`, or when a **full** report of a **different** incarnation of
that machine doesn't name the attempt. Nothing else does. Three refusals for a reason of the job's own (`job_fault`, not the machine's) end it as
`lost` with the reason. A machine refusal delays the next try of that job there a minute, doubling up to ten; other machines
can take it at once. `unknown` is not stored: it is what a job is called whose machine has not been heard for 45 s.

A different incarnation whose record has the attempt with `began` and no `end.json` reports `interrupted`; phase 1 makes that `lost`.

## The record

One SQLite file, WAL, `synchronous=FULL`, one writer. Tables: `meta` (generation, disk id), `tokens`, `machines`, `jobs`, `attempts`
(one row per grant, with machine, incarnation, generation, state, use, end), `first_windows`, `first_jobs`, `use_history` (project, job name or
command, seconds, peaks, machine), `decisions` (every grant with alternatives and estimated finishes; a wait when its kind
changes, and at most every five minutes when its machine or holders do, or one resource for another; a week of them; of a wait only the names of the other machines it could have), `samples` (per machine per minute). Ids are never used twice, across
generations too.

The coordinator starts as `python3 -m pool.coord --dir <state> --listen <address>:<port>`; `python3 -m pool.coord admin --dir <state>` with `token client
<name>` prints a client's token, with `lost <machine>` declares a machine's attempts over, with `recover` starts a new generation.

Both long-running programs install themselves, since they know their own system: the package at `<dir>/app/pool`, then in `<dir>/app` `python3 -m
pool.runner install`, or `python3 -m pool.coord install --dir <state> --listen <address>:<port>`: the user service with lingering, or a plain process
where there is none; repeating it updates and restarts; it says one sentence and exits other than 0 when it cannot. `pool.runner
uninstall` takes back what it did outside its directory, once the coordinator has every end and log.

`meta.disk_id` equals a file beside the record that no backup carries. When it doesn't, or on request, the coordinator starts a new
generation in `recover`: it accepts submissions and answers questions, grants nothing, and leaves when every machine has sent a
full report stating the new generation or been declared lost. A machine already `out` in the copy with no open attempt or report due need not
report until it is to work again. A late signed result attaches to a `lost` job without reopening it. The new generation is higher
than any the lost record can have given: the larger of the stored one plus one and the clock in microseconds, and job ids go on from the highest known plus 100000 and the copy's age in seconds. An attempt a report names that the record doesn't have is entered from its grant, job and key included: a grant's submission keeps
what was submitted beside what was filled in (`asked`). Grants are signed with a secret of the record, so a runner cannot bring in a
job of its own. If a job of the same key was submitted meanwhile, the imported one stays and the newer id answers for it.

A backup is this file alone. Once backups begin, a machine added, renewed or reopened from `out` gets no grant until a
copy that includes the change is said to be safe (reason `recover`). Keep and restore the latest complete copy.
After a restore a waiting job whose source state is not in the repositories ends as `lost`, saying that it has to be
submitted again; the log of an ended attempt that the coordinator lacks is
asked for again by leaving that attempt out of `acked`.

## Planning

`plan(now, jobs, machines, history) -> [Decision]`, pure, called on every change and every 5 s. How loaded a machine is, which each says every few seconds, is
no change: that waits for the next 5 s, and wakes nobody who holds a request open. Each waiting job gets exactly one
of: *start now on M*, or *wait*, with its reason and estimate. Advice that has been thought through:

- Conservative backfill over a timeline per machine. In order, each job takes the place and time that finish it first, counting its wait, the
  copy of its inputs, a cold or warm start and its expected length; a place in the future is a reservation, and a later job starts now
  only where it delays none. Reservations come out as the reasons and estimates, an exclusive job empties one machine this way
  and short jobs fill it, and nothing starves.
- Order: jobs put first by number, in their turn, jobs of a `first` window, foreground, background; within each by arrival, a job expected to take under two minutes counting as arrived
  ten minutes earlier.
- Running jobs count for processors and GPU time by measured use with a margin once they have run 20 s, by what is expected before; for
  memory by what is kept for them, or by what they use and a tenth where that is more; for GPU memory by what is kept for them, or by what they use where that is more. Load not from the pool is taken off first. The processors of a running background job are
  free for foreground work, which its runner puts before it.
- What is kept for a job on a machine whose facts say `"reserves": true` is what jobs like it used, not what it asks for (`reserve_gb` in the
  grant; its limit stays what it asks for). From three runs of its name that went well: the highest peak of the last ten and a quarter more, and
  the median of their processors and a fifth more. Before: of what it asks for, the part that nine in ten of the project's jobs stayed under (three
  in four, of processors), once there are twenty that went well and took five seconds. All it asks for: with `once`, `in` and `alone`, on its second run, and on other machines. The
  runner lets such a job grow by its part of the memory that is free, less what jobs that keep their whole limit have not used yet. When less than the machine's reserve is, one of these jobs ends as `room` and is queued
  again, with all it asks for kept: a background job, else one beyond what is kept for it, the latest begun; so does one that grows faster than that.
  From what is left then a job may take up to three times what it asked for; such a one is the first to end, as `memory`.
- Of a card's memory likewise, on a machine whose facts say `"gpu_reserves": true` (`reserve_gpu_gb` in the grant): from three runs of its name that went
  well, the highest peak of the last ten and a quarter more; from twenty of its project that stated a claim, the part of it that half of them stayed
  below, and a tenth more. Nothing holds a program to less than the card has, so beside what is kept for each there stays, of what any one job there may still
  take until its claim, the part that the machine's facts give as `gpu_room` (absent: all of it), and all of it where one of them would not be run again. A job may go beyond its claim while the card has room. A job that is ready when the card
  has filled up since its grant waits there for it, for three minutes at most, before it is refused. When less than 1 GB
  is left with several jobs on it, one ends, the latest to begin: of those beyond their claim, as `memory`; else, where more than one is beyond what was
  kept for it, of these, as `room`.
  After two minutes a running job keeps (`use.kept_gpu_gb`) no more than twice its peak until then and 1 GB, settled once, unless its whole claim is kept.
- While a job waits for a card, a machine that has one it could use takes no job without `gpu` that another machine can take.
- `risky` changes nothing but that a machine with a `share` takes none. (Until 28 December such a job had its card alone.)
- Once a job has waited ten minutes, only what fits beside it starts before its turn, or what is surely over by then: by its limit, or
  what is expected of it, and a minute to be prepared; once a machine has been kept free for it that way for 45 minutes, by its limit alone. (Until 28 December four
  times what is expected. Lengths are spread so widely that this kept nearly all out, and the GPU machine stood idle before each exclusive job. An evening's jobs
  planned again wait a third less, exclusive ones a fifth longer.)
- An exclusive job has no precedence. (Until 28 December those that waited already when one began came right after it, to empty the machine
  once. With a long line that let twelve of them, two hours younger, go before a hundred others and held two of three GPU machines for as long.
  Six hours of that day planned again: 9 min of waiting at the mean instead of 14, 44 instead of 34 for the exclusive ones.)
- A job for which a machine is kept free stays with it unless it would end ten minutes sooner on another. Its neighbours outlast their
  estimates, so that another always seemed sooner: jobs that waited over ten minutes for 16 processors changed their machine 200 times.
  Before one put first by number only that starts what its limit ends in time.
- An exclusive job starts where less than a twentieth of the processors is in use from outside the pool, and where an eighth is, beside running jobs, no machine is emptied for it: others would only
  take the room again before it could start.
- A background job starts on a machine that the pool may switch off only beside a foreground job there, and asks for no machine, until it has waited two hours.
- Expected length: the job's history, without runs that failed within five seconds and with those that reached their limit, else the mean of the project's jobs that use a card, or of those that
  don't, but no more than its limit, else (the project has no three runs) its limit. What a running job has left is the median of what those of its runs
  had left that lasted longer than it has so far; without such, of the project's of its sort; without three of these, its limit, or as long again. A reservation behind a job that outlives its expectation moves,
  and the estimate says "about". An exclusive job's turn comes when the last of n jobs ends, later than any one is expected to: of each, the length that n runs all stay under half of the time.
- Among places that finish within a tenth of each other, or five seconds, the one whose machine other waiting or usual work needs least; then one the
  pool would not switch off anyway; then the fullest, so that the emptiest runs dry.

A reason is `{"kind": "cores|memory|gpu|gpu-memory|disk|alone|aside|workspace|input|local-rule|unreachable|recover|project|none-fits", "machine", "holders": [<job>…],
"until": <unix or null>, "text": "<one sentence>"}`. A job no eligible machine in the record could serve, or whose project none takes, is refused at submission
(`409 none-fits`), even during recovery or before its inputs are ready. If it becomes impossible later it waits with that reason.

## On a worker's disk

`~/.local/share/devcloud-pool/`: `config.json` (coordinator, name, token, `lock`, `rule`, `share`, `line`, `awake`, `claim`, `serve`, `systemd`), everything beside it, `store/` (`id`, `generation`, `attempts/<job>-<attempt>/`
with `grant.json`, `refused.json`, `began`, `end.json`, `log`, `out/<path>`), `repos/<owner>/<repo>.git`, `ws/<id>/`.

- An output is a copy (reflinked where the file system can) made when the job ends, or when a consumer first names it while the workspace
  is still as the job left it. Never a hard link: some tools rewrite files in place.
- A runner serves `out/` on its tailnet address, read only, one output per ticket: `<attempt>/<path>`, an expiry, and an HMAC whose
  key is the SHA-256 of the runner's token, which both sides have.
- Ignored files stay in a workspace between jobs (build trees); tracked and untracked files become exactly the source state's.
- A workspace whose last job's files were not yet synced when the machine went down is emptied before its next use: such files can be there at their
  full size and hold zeros, which a build tool takes for finished work. A continuation there is refused.
- Room is made when less than a tenth of the disk or 30 GB, whichever is less, is free: outputs past retention first, then workspaces least recently used, never a busy
  or reserved one. Already with half as much again free, outputs older than six hours go to the coordinator's disk, and those older than one hour when the workspaces were not enough. Where the
  machine's cloud bills for what leaves it (`facts.cloud`), an attempt's outputs of more than 64 MB are not sent: they go for good, after twelve hours in the first case and three in the second, and never
  while a job names them. (Until 28 December all were sent, uncompressed: 1.9 TB in two days, a third of what the machines cost.) The machine is short of disk below half its reported threshold (`now.disk_wanted_gb`), below 10 GB when absent.
- `lock`: a file of the predecessor's queue that a unit of its own keeps locked while the machine is in the pool, also while the
  runner restarts. `rule`: a command that says by its exit status whether a job may start now, and why not on its output. With status 75 the jobs that
  run stand still as well until it says otherwise, for work of the machine's owner that must have the processors; their time limits wait with them, and their `doing` begins with
  "stands still". One that has stood for ten minutes and had run for less than five before ends as `still`, to run again elsewhere, where its grant said `elsewhere`.
- `share`: `{"cores", "gb", "gpu_gb", "jobs", "limit_s"}`, each optional: the part of the machine that is the pool's. It is all that the reports tell of it (`facts.share`: `{"jobs", "limit_s"}`), and
  nothing runs `--alone` or `--risky` there. With `limit_s` only jobs whose `--limit` is no longer go there, so that the machine's owner never waits longer than that for it.
  All the pool's jobs together get `cores` processors at most: the runner says so to their slice when it starts.
- `line`: a command, for a machine whose own line stays, where other people's jobs stand too. It is run once for each job, takes a place in that line for what
  `DEVCLOUD_LINE_NAME`, `_MINUTES`, `_CORES`, `_GB`, `_GPU` and `_ALONE` say (1 or 0; `--risky` counts as alone), counted from `DEVCLOUD_LINE_SINCE` where the line can (when the job was submitted, in Unix seconds: one that waited for another's checkout has waited already), makes the file `DEVCLOUD_LINE_TURN` when the job may begin, and holds the machine for it until a
  SIGTERM or the end of its standard input. What it printed last is the job's `doing` ("waits in the line of <machine>: …"), and the attempt says afterwards when its turn was (`turn`). `facts.line` tells the planner to send whatever may run there at once: that line weighs jobs
  against each other, not the pool. The checkout comes after the turn, so what waits takes no disk, though it counts in the place's time. The place outlives the runner: a process of its own holds it (`line.lock`), and gives it back when the attempt's directory says that
  nothing of it runs any more. One that ends before the job ends the job (`limit`, by its supervisor). A job without a `--limit` is not sent to such a machine; with `line` a `share` has only `limit_s`, and `--alone` is allowed.
- `awake`: the path of a file to hold a shared lock on while a job runs or is granted, without which none starts; or two commands, one run before the first attempt starts and one after the last ends. Machines switch themselves off by their own
  measures (an ssh connection, load, GPU use), none of which a runner that only calls out makes.
- `claim`: `{"take", "every_s", "release"}`, two commands: the first is run when the runner starts and then every so often (an hour unless said), the
  second when the machine leaves the pool. They tell whoever works there by hand, in that machine's own way.
- `busy_cores` counts all processes but those at nice 19: work that stands aside takes no room. `now.load_cores` (optional) is what work outside the
  pool would use if it could, in processors, and may exceed the machine's.

On macOS a LaunchAgent (`com.doperpowers.devcloud-pool-runner`) keeps the runner, and a job is watched instead of held by a control group. Its graphics
part is told as one card whose memory is the machine's, and a program on it takes there all the memory it has, since both are one.

Each attempt has a directory of its own, short enough for a socket's path, in its environment as `DEVCLOUD_RUNTIME` and `TMPDIR`, removed at its end: a
daemon that programs find again by a fixed path of the user would otherwise be shared between two jobs and end with the first. A repository points such a path there with
`[env]` in `devenv/pool.toml`, whose values may use `$DEVCLOUD_RUNTIME`, `$DEVCLOUD_CORES`, `$DEVCLOUD_GB`, `$DEVCLOUD_GPU` and `$HOME`. A workspace holds the bytes of the Mac's
disk: no conversion of `.gitattributes` applies.

A repository's `devenv/pool.toml` (optional): `wrap` (a command prefix the shell line runs under), `prepare` (a command run in a workspace before the
job when one of `prepare_on`'s files changed), `outputs` (kept from every job). The job's environment has `DEVCLOUD_JOB`,
`DEVCLOUD_CORES`, `DEVCLOUD_GB`, and the same number as `CMAKE_BUILD_PARALLEL_LEVEL`, `CARGO_BUILD_JOBS` and `PYTEST_XDIST_AUTO_NUM_WORKERS`,
since a tool that counts the machine's processors instead starts too much, and `SCCACHE_SERVER_UDS`, so that each job's compiles run in
its own sccache server, inside its limits.

## On the coordinator's disk

Every ten minutes a project's repository with more than 64 packs has them rolled up. Source states of more than a week (a day where less than 15 % of the disk
is free) go, except the newest hundred and those of jobs that have not ended; a Mac that packs against one that went is told what there is (`need-source`).
Outputs kept there lie compressed (`tar` in the record has 2 added). Where less than a tenth of their disk is free, the largest and oldest go before their time: none of a job
that ended within twelve hours or that a job submitted since then names, none that somebody asked for or that a job names which has not ended.

# Phase 2: machines that come and go, reruns, cost

`coord/` gains `clouds.py` (carries out changes and looks at the clouds), `grow.py` (a pure function), `report.py`, and `cloud/` (one module per
provider). Requests to a cloud are made outside the record's transactions, by one thread per account.

## What the person's profile says

`pool.toml` in the private profile's `devcloud/` directory, read on a Mac by `devcloud pool profile`, which looks the secrets up and posts all of it.
The coordinator keeps accounts with their secrets in `clouds.json` (0600, beside the record, in no copy and in no answer) and kinds in the record.

    ssh_keys = ["ssh-ed25519 …"]                 # who may log in on a machine the pool makes, as user `dev`
    tailnet_secret = "<Secret Manager id>"       # the OAuth client that may only add workers
    [[account]]
    name = "a"; provider = "gce" | "hetzner"; secret = "<Secret Manager id>"; vars = {}
                                                 # vars.billing = "<any word>": paid by another bill than the cloud's other accounts. When a cloud refuses
                                                 # a start because nobody pays, none of that bill's machines is let go when idle: it couldn't come back
    [[kind]]
    name = "big"; account = "a"; type = "<the cloud's>"; places = ["zone", …]; spot = true     # each place on Spot, then each on demand; "only": never on demand. The cheapest place first, else in this order
    cores = 48; gb = 188; gpus = [{name, gb}]    # until a machine of the kind has said it itself
    disk_gb = 300; image = "<optional>"; setup = "<a script beside this file, run as root at the first boot>"
    projects = ["owner/repo"] | "all"; idle = "15m"; delete_after = "1d"; make_after = <optional: "1h", a new one only for a job that has waited so long>; most = <optional number>; price = <optional, per hour>; slow = <optional: how many times the processor time it takes for the same work, for the choice among kinds>

`POST /v1/profile {"ssh_keys", "tailnet": <secret>, "accounts": [{"name", "provider", "secret", "vars"}], "kinds": [Kind]}` replaces the whole. A machine whose
kind is no longer there works on and goes when idle. An account with machines left can't be dropped.

## A cloud, as the coordinator uses it

    cloud = open_account(provider, secret, vars, state_dir)
    cloud.create(name, place, type, spot, disk_gb, image, labels, user_data, metadata) -> Seen
    cloud.get(name, place) -> Seen | None          None only on the cloud's word that there is no such machine
    cloud.list(label, value) -> [Seen]             all of them or an exception
    cloud.start(name, place, metadata); cloud.stop(name, place); cloud.delete(name, place)
    cloud.price(type, place, spot, disk_gb) -> {"on", "off", "currency"} per hour | None      off: what it costs while stopped
    cloud.STOPS, cloud.BILLED_HOURLY      whether a stopped machine costs less; whether a started hour is paid in full

    Seen {"name", "place", "power": "starting"|"on"|"stopping"|"off"|"suspended", "labels", "made": <unix>, "started": <unix or None>, "spot", "type", "address", "disk_gb"}

- `No(kind, text)`, with kind `quota`, `unavailable`, `limit` or `invalid`, says that the cloud has refused and nothing of the request will happen. Every other
  exception, `NotKnown` above all, means *not known*, a refusal to read included. A create is `No` only when the cloud says it failed.
- `create` may be repeated with the same name and place, whatever became of the earlier ones: it answers the machine there is. If that machine has
  another `devcloud-change` label it is `No("invalid")`.
- A name is `dcp-<kind>-<change id>` and never used twice. Labels: `devcloud-pool=<pool>`, `devcloud-role=worker`, `devcloud-kind`, `devcloud-change`; never `devcloud`.
- `start`, `stop` and `delete` of what is so already are no error, and an answer may come before the machine has got there: `get` tells.
- Before a stop or delete of a machine with `devcloud-pool` of another pool, or of one without labels that the record does not hold as its own, a provider need
  not object: the coordinator checks `get`'s labels first.

**Agents' hosts.** Once a minute `cloud.list("devcloud", "vm")` of each account says which there are (`coord/hosts.py`). The table `host_spans` has a line for each time
one was on, or off, with its price: `/v1/hosts` lists the open ones and `report` adds them up under `hosts`, beside the pool's sum. Nothing is ever asked of them, and an
account in the profile without kinds is only looked at. For that its key needs no more than to list instances and read machine types there.

## A machine's power

`machines.config.cloud` = `{"account", "place", "name", "kind", "spot"}` or absent; `machines.power` (JSON) = `{"is", "since", "change", …}`:

| `is` | Means | Leaves to |
|---|---|---|
| `starting` | a create or a start is committed, no report since | `on` at the first report; `off` or `gone` if it fails |
| `on` | heard, or never managed | `leaving`; `off` or `gone` when the cloud says so (a confirmed loss) |
| `leaving` | asked to go; takes no grant | `on` if it says no or is wanted again; `stopping`, `deleting` once the runner has said yes |
| `stopping`, `deleting` | the cloud is asked | `off`, `gone` |
| `off` | switched off, its disk kept | `starting`, `deleting`; `on` if someone else started it |
| `gone` | deleted; its state is `gone` too | nothing |

A `changes` row is the intent: `{id, machine, what: create|start|stop|delete, made, why, by, state: open|done|failed|dropped, step, tried, next, ended, error}`. It
is committed before the first request, a machine has at most one open, and it stays open until the cloud has said that it failed or the thing asked for is seen.

- **Create.** The machine's row, its token (an HMAC of its name under the record's key, so that a restored record knows it) and the change are one commit. The offers
  (place, Spot or not) are tried in order, the next only after a `No`. Anything unclear repeats the *same* request. While it is open its capacity is in the plan as
  a machine that is ready at `made` plus the time the kind took before.
- **Never up.** A machine that has not reported 15 minutes after it was made, or three times the usual time if that is more, has failed: it never had a grant, so it is deleted (one the pool made)
  or left alone, and the kind counts a failure. Such a change is marked `unheard` and is dropped if a report arrives before the cloud is asked.
- **Failures.** A machine that comes up without the GPU its kind has is one of the kind's. After the n-th in a row a kind, or a stopped machine, is not tried for 2^n minutes, an hour at most. A success clears it.
  A stopped machine whose zone has no room is tried every minute for half an hour, then every ten: on 28 December a GPU machine that was taken back came up at the tenth request, seven minutes later.
- **Leaving.** `wait` carries `"leave": {"change": <id>, "how": "stop"|"delete"}` to a runner whose facts say `"leaves": true`. The runner answers in its reports with
  `"leaving": {"change": <id>, "ok": true, "kept_until": <unix or null>}` or `{"change", "ok": false, "why"}`; null while it is busy with it. It says yes only when it has no attempt that is not over, nothing the
  coordinator lacks, nobody connected, and has sent its kept outputs away (below); that yes is on its disk first, and from then on it refuses grants until a `wait` without `leave` or the next boot. Before the cloud is asked, the coordinator looks once more whether anything needs the machine. For `delete`, an output that could not be sent makes it a no. For `stop`, one over 256 MB (64 where the cloud bills for it) stays, and
  `kept_until` is when the last of those left behind runs out, and the machine is not deleted before.
- **Idle.** On, open or draining, heard, no job open there, no queued job that needs its workspace or an output there, nobody connected, not closed by its
  own rule (`ruled`: its owner's work may be between two steps), less than half a processor used from outside the pool, for the kind's `idle` since the last time one of these was not so. Where the cloud bills by the started hour, a machine goes only in the last five minutes of
  one, since it costs nothing until then. A cloud where a stopped machine costs the same deletes instead of stopping. An output that a queued job needs keeps no
  machine that is to be deleted, idle or by hand: it is sent away before the runner's yes, and the job may wait for hours for something else.
- **Nobody pays.** When a cloud refuses a start or a creation because billing is off, no machine of that cloud is asked to go or deleted until one starts there again:
  what runs goes on running, what stops doesn't come back. The clouds say it nowhere else (Google's project still reads as paid), so six hours after the last such refusal, when a machine would go,
  one that is off is started to see. Where none can be tried (none is off, or the start is refused for another reason), one goes in six hours. A person who knows of a closure sets the row's time ahead; no answer of the cloud's lifts that one.
- **Deleting a disk.** A disk may hold what nobody else has: an end not told, an output still in its days. So it is deleted only on its runner's word, the yes to a
  `leave`, kept as `power.consent {kept_until}` until the machine is on again or the record is restored. An `off` machine unused for `delete_after`, counted from its last work (`power.worked`), is deleted if
  the pool may, it has that consent and `kept_until` has passed. One that went off without it is started "to hand over what is on its disk" (which counts as no work) and asked, and so is one whose output a queued job waits for. By hand,
  `down --delete --force` skips the consent.

**A confirmed loss**: the machine has not been heard for 45 s and the cloud has said twice, 15 s apart, that it is off or not there; or a full report with another boot id does not carry the attempt on. A suspended machine is
not off: its jobs may go on. Each open attempt there gets state `lost`, and the job goes back to `queued` with `reruns` one higher and `rerun_of_unknown_end` true, or is over, as `cancelled` or `lost`, with `--once`, after a cancel, with `in`, or after three reruns.
If the machine comes back while the job still waits and reports a real end, that is the job's end. If it reports a running attempt whose job has moved on, `wait` stops it by name.
`interrupted` under the same boot id is no loss of the machine: the job ends as `lost`.
A job that ran twice has one log: `jobs.before` lists `[attempt, bytes (null until the next grant settles it), why it ended]`, what those printed comes first, and `X-End.log_bytes` is the total to come.
A place in it never changes: where bytes are missing, as after a restore, one line says so and `X-Next` is the place after them.

**Recovery** also waits until every account has listed its machines once. A machine with this pool's labels that the record lacks is entered from its labels and has to report. One that is off, and was started since
the copy or may have been, counts as a missing report.
Until it is over nothing about a machine is decided by time, only by its report or by the cloud's word, asked by name twice after the list, that it is down. Open stops and deletes of before the copy are dropped with every consent. A machine
the record calls `gone` and a listing shows is deleted again only if it had agreed to go; otherwise it is taken up.

## Outputs that outlive their machine

    POST /v1/runner/output?job=&attempt=&path=<quoted>&mode=<octal>&tar=<0|1>&until=<unix>   + the bytes, with their Content-Length

`{}` once it is on the coordinator's disk; `507 {"code": "no-room"}` when it doesn't fit (the coordinator keeps 5 GB free). It serves them at its own address under `/out/<job>-<attempt>/<path>`, with the
runner's rules for tickets and forms (`X-Ticket`, `X-Mode`, a directory as tar), and removes them at `until`. A ticket names the worker while it is up and the coordinator
otherwise. When only a stopped machine has it, `ticket` answers `202 {"code": "starting"}` and that machine is started.

## A new machine's first minutes

`user_data` is a shell script that cloud-init runs once as root. It makes the user `dev` (keys, sudo, lingering), joins the tailnet as an ephemeral node with a one-time key, turns
BBR on, bounds the user's memory below the machine's, runs the kind's `setup`, then as `dev` fetches `GET /v1/runner/app` (a tar.gz of `pool/`, with the runner's token), writes `config.json` and runs
`pool.runner install`. A failure is told with `POST /v1/runner/trouble {"text"}` (the end of its log), kept with the change and shown.
A unit at every boot joins the tailnet again when the node is forgotten, with the key in the instance's metadata `devcloud-join`, which `start` sets anew.
`config.json` of such a machine has `"self_stop": 3600` (and may have `power_off`, a command, and `outside_cores`, how much work from outside the pool counts as none): with no answer of the coordinator for that long, and by the rules of leaving otherwise, it powers itself off.

## Asking by hand

| Request | Answer |
|---|---|
| `POST /v1/machines/<name>/up` | starts a stopped machine that may be started: the `Machine` |
| `POST /v1/kinds/<name>/up` | one more of that kind, whatever waits: the `Machine` |
| `POST /v1/machines/<name>/down` `{"how": "stop"\|"delete"}` | lets it go when it can, without waiting for `idle`; `"force": true` deletes one that is off with what is on its disk |
| `GET /v1/report?from=<unix>&to=<unix>` | below |

`Machine` gains `cloud`, `power` and `price`; `top` gains `kinds`: `[{"name", "projects", "paused_until", "error"}]` and `changes`: the open ones and the last ten.

## What jobs compiled

`devcloud pool coordinator <target> --cache GB` runs `pool.coord.cache` beside the coordinator on the next port: bytes by key at
`<url>/<owner>/<repository>/<key>` for `GET`, `HEAD` and `PUT` (`Content-Length`, at most 256 MB) with `Authorization: Bearer <token>`. A job
has the address up to its project as `DEVCLOUD_CACHE` and the token as `DEVCLOUD_CACHE_TOKEN`; a token opens its own project's entries only and holds
for 14 days. A key is 8 to 300 of `A-Za-z0-9_.-/`. An entry goes when the store is over its bound or the disk short, the least recently used
first. It isn't synced, so a reader checks what it gets. A build that gets no answer goes on without. `state/cache-use.json` counts by the
hour what was asked for (`asked`), was there (`had`) and came (`came`), and the bytes `out` and `into`; `report` has their sums as `compiled`.

## The report

    from, to
    cost          {"USD": {total, jobs, idle, off}}
    machines      [{name, kind, on_h, jobs_h, background_h, idle_h, off_h, unpriced_h, cost, idle_cost, off_cost, cores: [used while it had jobs, has]}]
    unpriced      [machine]
    projects      [{name, jobs, h, unpriced_h, cost}];  sessions: the same and `project`
    waits         {jobs, waited, s, starting_s, wasted, wasted_s}      foreground, over 60 s
    waste         [{job, name, by, project, machine, better, at, lost_s, waited_s, cause, why}]
    idle          [{machine, h, cost, why|null}];  asked: [{project, name, runs, cores|gb|gpu_gb: [asked, used]}]
    starts        [{what: create|start, name, times, took_s, jobs, waited_s}];  failed_starts: [{what, name, at, error}]
    cut_short     [{job, name, project, machine, h, cost}];  first: [{project, until, why, by}]

- A cost is an object of currency to amount, `{}` where no price is known; currencies are not converted. `h` is hours of a machine's time, divided among the jobs that ran.
- **Cost** comes from `power_spans(machine, since, until, is, price)`, one row per stretch at one price, a price being `{"on", "off", "currency", "stops", "hourly"}`. The cost of a time with jobs is divided among the
  machine's jobs, each counted from its grant, in proportion to the largest share of cores, memory or GPU it had by its figures; the rest of the time is idle and belongs to no project.
- **Waste** moves each foreground job that waited over 60 s, alone and in hindsight, into room nobody used: with the machines' recorded load and grants, the jobs' real lengths, a cold or warm start and the copies. All other jobs stay where
  they were, and room given to one is gone for the next, so the seconds are a lower bound and may be summed. More than 60 s sooner is waste. `cause` is `forecast` where a length came out differently than expected.
- `samples` therefore also hold `pool_gb` and the machine's `state` at that minute.

## From outside the coordinator

`devcloud pool sweep`, beside the copy on the always-on Mac, lists each account's machines with the pool's labels. It deletes one only when the latest copy is not in recovery, is newer than the machine by ten minutes, and does not
have it, at two looks ten minutes apart. It says what it did, and what it left alone for want of proof.
