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
| `POST /v1/jobs` — body: one line of JSON (`Submission`), then the pack's bytes | `{"id": 412}`; `409 {"code": "need-source", "have": [<commit>…]}` when objects are missing: `have` is what the coordinator holds of that project, newest first |
| `GET /v1/jobs?state=&project=&limit=`, `GET /v1/jobs/<id>` | `Job` objects |
| `GET /v1/jobs/<id>/log?from=<byte>&wait=<s>` | the bytes from there, with `X-Next: <byte>`, `X-State: <state>` and, once final, `X-End: <json>`. Held up to `wait` seconds while nothing is new. Before the job runs, `X-Reason` says why it waits |
| `POST /v1/jobs/<id>/cancel` | the `Job` |
| `POST /v1/jobs/<id>/ticket` `{"path": …}` | `{"url": …, "ticket": …}` for one output on its worker |
| `GET /v1/top`, `GET /v1/machines` | the pool as it stands; `machines` in short |
| `POST /v1/machines`, `POST /v1/machines/<name>` | add; change `projects`, `permissions`, `state` (`open`, `draining`; `out`: taken out for a time; `gone`: not there any more, no place for a job, refused while one is open there) |
| `POST /v1/first` `{"project", "seconds", "why", "by"}` | the window, or `409` naming the one in force, who has it and until when |
| `POST /v1/projects` `{"project", "pool_toml": <text or null>}` | what stands in for `devenv/pool.toml` in that project's checkouts that have none; a `Grant` carries it as `pool_toml` |
| `GET /v1/backup` | the record as one SQLite file, its name in `X-Copy` |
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
- `X-Reason` is the `Reason` as one line of ASCII JSON, and `X-Machine` names the machine once granted. `GET …/log` takes `state=<the X-State last seen>`
  too, and an answer held open is sent at once when the state, the reason or the machine is another one.
- With `in`, the workspace stays as its job left it and the submission's source state is not applied. An input of `after` lands at the same
  path below the checkout's root; `cwd` and `out` count from there too.
- Connections are kept alive. A body is read to its end, or the connection closed, before an error is answered.
- `after` with `"path": null` is the order alone, without a copy. An `after` with a path and `in` together are refused:
  a continuation takes the workspace as it is. `limit_s` is a finite positive number or null.

Answers the client reads:

    Job      {"id", "state", "unknown": <bool>, "project", "worktree", "commit", "dirty", "name", "command", "by", "asked": <needs as submitted>,
              "needs": <needs as used>, "limit_s", "background", "once", "first": <bool>, "on", "after", "in", "out",
              "submitted", "attempt", "machine", "granted", "began", "ended", "doing", "use", "end": End or null, "why": <of cancelled and lost>,
              "workspace": {"id", "fresh", "from"} or null, "outputs": [<path>…],
              "reason": Reason or null, "estimate": {"start", "end"} or null, "rerun_of_unknown_end": <bool>}
    Machine  {"name", "state", "heard": <unix>, "reachable": <bool>, "projects": [...] or "all" , "permissions": {"start", "stop", "delete"}, "ssh",
              "facts", "now", "running": [<job>…], "granted": [<job>…]}
    top      {"now", "generation", "recover": {"waiting_for": [<machine>…]} or null, "machines": [Machine…],
              "jobs": [Job… not final, in the order they are served], "first": [{"project", "until", "why", "by"}…], "recent": [Job… the last 10 ended]}

`POST /v1/machines` `{"name", "ssh", "projects", "permissions", "owner"}` answers `{"token": <the runner's, shown once>}`; for a name that exists it
changes the rest and gives a new token with `"renew": true`, unless `"holds"` is the SHA-256 of the token it has: so a machine is told
the new address of a restored record without a new token, which recovery forbids. Renewal forgets the old store. It is refused (`409 machine-in-use`)
while a grant is open, a recovery report is due or the machine was heard in the last 45 s, except for a machine declared lost
or one already `out` with nothing open or due.

A ticket's `url` is `<serve>/out/<job>-<attempt>/<path>`, fetched with the header `X-Ticket`: a file as its bytes with `X-Mode`, a
directory as a tar stream with names relative to it. For a
path that was not kept but may still be, `ticket` answers `202 {"code": "keeping"}` and asks the runner to keep it; ask again. For one that cannot be
had, `410` with the reason.

### Runner

The runner holds one `wait` open and posts a `report` whenever something of its own changed, and at least every 5 s.

| Request | Meaning |
|---|---|
| `POST /v1/runner/report` (`Report`) | `{"generation": 7, "acked": [[412, 1]], "gaps": [{"job", "attempt", "at": <byte>}]}`: attempts done with, and logs to be sent again from a byte |
| `POST /v1/runner/wait` `{"incarnation", "seen": <n>, "wait": 25}` | `{"generation": 7, "n": <n>, "grants": [Grant…], "stop": [[411, 1]…], "keep": [{"job", "attempt", "path"}…], "reserved": ["<workspace>"…]}`. The whole list as it stands, sent at once when it is not the one `seen`: nothing depends on a message having arrived |
| `POST /v1/runner/source` `{"project", "commit", "have": [<commit>…]}` | a pack |
| `POST /v1/runner/log?job=&attempt=&at=<byte>` + bytes | `{"at": <next byte>}`; bytes the coordinator has already are dropped, a gap is refused with where it stands |

A log gap is `409 {"code": "gap", "at": <byte>}`. An end is in `acked` only once the coordinator has committed it **and** has the log up to
its `log_bytes`; the job is `finished` from the commit on.

`Grant`: `{"job", "attempt", "generation", "incarnation", "submission": Submission with every figure filled, "workspace": "<id or null>",
"gpu": <index or null>, "inputs": [{"job", "attempt", "path", "url", "ticket"}]}`.
In a grant, `submission.in` names the job on the workspace; if it differs, `submission.asked_in` carries the id submitted.

`Report`:

    {"incarnation": "<boot id>/<store id>", "seq": 1041, "full": true, "generation": 7,
     "facts": {"os": "linux", "arch": "x86_64", "cores": 16, "gb": 62.7, "reserve_gb": 4, "disk_gb": 300, "serve": "http://<address>:<port>", "gpus": [{"index": 0, "name": "…", "gb": 24}]},
     "now": {"open": true, "why": "", "busy_cores": 9.1, "pool_cores": 6.0, "free_gb": 31.0, "disk_free_gb": 54, "gpus": [{"index": 0, "use": 0.2, "used_gb": 5.1, "pool_gb": 4.0}],
             "disk_wanted_gb": 30, "people": 1},
     "workspaces": [{"id": "ws7", "project": "…", "worktree": "…", "commit": "…", "job": 412, "attempt": 1, "busy": false}],
     "attempts": [{"job": 412, "attempt": 1, "state": "preparing|running|ended|refused", "doing": "copying build/bin", "began": <unix>,
                   "use": {"cores": 5.2, "gb": 9.0, "gpu": 0.2, "gpu_gb": 3.1}, "why": "", "job_fault": false, "end": End or null, "outputs": ["build/report"], "not_kept": {"build/bin": "<why>"},
                   "log_bytes": 5120, "workspace": {"id": "ws7", "fresh": false, "from": 398}, "grant": Grant (full reports only)}]}

`End`: `{"exit": 0 | null, "signal": null, "why": "exit|cancelled|memory|machine-memory|limit|gpu-fault|interrupted", "began", "ended", "peak_gb", "cpu_s",
"gpu_gb", "log_bytes"}`. `memory` means over its own limit, `machine-memory` that the machine had none left while
the job kept to it. `interrupted` means the machine restarted or the supervisor died: the command is over and its status is not known.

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
(one row per grant, with machine, incarnation, generation, state, use, end), `first_windows`, `use_history` (project, job name or
command, seconds, peaks, machine), `decisions` (every grant with alternatives and estimated finishes; a wait when its kind,
machine or holders change), `samples` (per machine per minute). Ids are never used twice, across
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

`plan(now, jobs, machines, history) -> [Decision]`, pure, called on every change and every 5 s. Each waiting job gets exactly one
of: *start now on M*, or *wait*, with its reason and estimate. Advice that has been thought through:

- Conservative backfill over a timeline per machine. In order, each job takes the place and time that finish it first, counting its wait, the
  copy of its inputs, a cold or warm start and its expected length; a place in the future is a reservation, and a later job starts now
  only where it delays none. Reservations come out as the reasons and estimates, an exclusive job empties one machine this way
  and short jobs fill it, and nothing starves.
- Order: jobs of a `first` window, foreground, background; within each by arrival, a job expected to take under two minutes counting as arrived
  ten minutes earlier.
- Running jobs count for processors and GPU time by measured use with a margin once they have run 20 s, by their figure before; for
  memory and GPU memory always by their limit. Load not from the pool is taken off first.
- Expected length: the job's history, else its limit, else the project's median. A reservation behind a job that outlives its expectation moves,
  and the estimate says "about".
- Among places that finish within a tenth of each other, the one whose machine other waiting or usual work needs least.

A reason is `{"kind": "cores|memory|gpu|gpu-memory|disk|alone|workspace|input|local-rule|unreachable|recover|project|none-fits", "machine", "holders": [<job>…],
"until": <unix or null>, "text": "<one sentence>"}`. A job no eligible machine in the record could serve, or whose project none takes, is refused at submission
(`409 none-fits`), even during recovery or before its inputs are ready. If it becomes impossible later it waits with that reason.

## On a worker's disk

`~/.local/share/devcloud-pool/`: `config.json` (coordinator, name, token, `lock`, `rule`, `awake`, `claim`, `serve`, `systemd`), everything beside it, `store/` (`id`, `generation`, `attempts/<job>-<attempt>/`
with `grant.json`, `refused.json`, `began`, `end.json`, `log`, `out/<path>`), `repos/<owner>/<repo>.git`, `ws/<id>/`.

- An output is a copy (reflinked where the file system can) made when the job ends, or when a consumer first names it while the workspace
  is still as the job left it. Never a hard link: some tools rewrite files in place.
- A runner serves `out/` on its tailnet address, read only, one output per ticket: `<attempt>/<path>`, an expiry, and an HMAC whose
  key is the SHA-256 of the runner's token, which both sides have.
- Ignored files stay in a workspace between jobs (build trees); tracked and untracked files become exactly the source state's.
- A workspace whose last job's files were not yet synced when the machine went down is emptied before its next use: such files can be there at their
  full size and hold zeros, which a build tool takes for finished work. A continuation there is refused.
- Room is made when less than a tenth of the disk or 30 GB, whichever is less, is free: outputs past retention first, then workspaces least recently used, never a busy
  or reserved one. The machine is short of disk below half its reported threshold (`now.disk_wanted_gb`), below 10 GB when absent.
- `lock`: a file of the predecessor's queue that a unit of its own keeps locked while the machine is in the pool, also while the
  runner restarts. `rule`: a command that says by its exit status whether a job may start now, and why not on its output.
- `awake`: the path of a file to hold a shared lock on while a job runs or is granted, without which none starts; or two commands, one run before the first attempt starts and one after the last ends. Machines switch themselves off by their own
  measures (an ssh connection, load, GPU use), none of which a runner that only calls out makes.
- `claim`: `{"take", "every_s", "release"}`, two commands: the first is run when the runner starts and then every so often (an hour unless said), the
  second when the machine leaves the pool. They tell whoever works there by hand, in that machine's own way.
- `busy_cores` counts all processes but those at nice 19: work that stands aside takes no room. `now.load_cores` (optional) is what work outside the
  pool would use if it could, in processors, and may exceed the machine's.

Each attempt has a directory of its own, short enough for a socket's path, in its environment as `DEVCLOUD_RUNTIME` and `TMPDIR`, removed at its end: a
daemon that programs find again by a fixed path of the user would otherwise be shared between two jobs and end with the first. A repository points such a path there with
`[env]` in `devenv/pool.toml`, whose values may use `$DEVCLOUD_RUNTIME`, `$DEVCLOUD_CORES`, `$DEVCLOUD_GB`, `$DEVCLOUD_GPU` and `$HOME`. A workspace holds the bytes of the Mac's
disk: no conversion of `.gitattributes` applies.

A repository's `devenv/pool.toml` (optional): `wrap` (a command prefix the shell line runs under), `prepare` (a command run in a workspace before the
job when one of `prepare_on`'s files changed), `outputs` (kept from every job). The job's environment has `DEVCLOUD_JOB`,
`DEVCLOUD_CORES`, `DEVCLOUD_GB`, and the same number as `CMAKE_BUILD_PARALLEL_LEVEL`, `CARGO_BUILD_JOBS` and `PYTEST_XDIST_AUTO_NUM_WORKERS`,
since a tool that counts the machine's processors instead starts too much.
