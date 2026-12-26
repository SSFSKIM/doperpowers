# devcloud pool — jobs go to machines, and the pool grows and shrinks with them

**Baseline.** The design the person approved on 2026-12-26. **Replaces, when its last phase lands,** the machine half of
`2026-10-21-devcloud-vm-driver-design.md` (one cloud machine per thread); the host image and boot of
`2026-10-15-devcloud-design.md` stay and become the `agent` role. **[P]** marks a provisional choice execution may
revise on evidence; anything unmarked under Design binds.

## Purpose

The person runs dozens of Claude Code sessions on two Macs. What the sessions mostly need from other machines is a place
for a job (a build, a suite, a render, a benchmark), and only sometimes a place for an agent to live. After this work a
session says what a job needs and nothing else:

    devcloud run --cores 8 --gb 16 -- 'cmake --build --preset release && ctest --preset release'

and the job starts on the machine where it finishes soonest, from the worktree as it was at that moment, and goes on if
the Mac sleeps. The pool gains machines when waiting work needs them and loses them when it doesn't. One command says what
runs, what waits and why; another says what it cost and what was wasted.

What the person asked for, in their words: "Waiting when there is a room, inefficient use of machine pool and compute
resources would be most part"; "Knowing cost and what has been inefficient, quickly surfacing it"; "Easily scaling for
work's load and shrinking when idle"; no money limits, "let the work decide it not external budget"; machines owned or
open "configurable per-machine"; an agent says its need and the tool picks; a command is enough for looking.

It must not become a source of approvals, something agents work around, or a cluster system to operate. The first user is
Palladion, whose hand-made predecessor (one line per machine, a content sync, a session that assigns machines) shows what
makes sessions switch without being told: their job starts sooner, it survives the MacBook, and "why am I waiting, and
until when" is one command. The primitive built is general: any repository's jobs on any Linux or macOS machine.

## Progress

- [x] (2026-12-26) Design approved by the person, including one queue for the whole pool.
- [ ] Spec review folded.
- [ ] Phase 0: trials, each verdict written where its question stands.
- [ ] Phase 1: first release.
- [ ] Phase 2: growth, shrinking, reruns, cost, `report`.
- [ ] Phase 3: all of Palladion's machines, exclusive and timed runs.
- [ ] Phase 4: the mini and the other projects.
- [ ] Phase 5: agent hosts on the same machine layer; the old scripts go.

## Terms

- **Pool**: the machines jobs may go to, with the one queue in front of them.
- **Worker / agent**: a machine's role. A worker runs jobs and holds no personal secret. An agent host is today's devcloud
  host, on which Claude Code lives.
- **Coordinator**: the one program that holds the record of jobs, grants and machine changes and decides who goes where.
- **Runner**: the program on a worker that starts, limits and measures its jobs.
- **Workspace**: a directory on a worker holding one project's checkout with its build tree.
- **Source state**: the files of a worktree (tracked, and untracked but not ignored) at the moment of submission, named by
  their content.
- **Grant**: the coordinator's durable decision that attempt *n* of a job runs on one machine.
- **Foreground / background**: work someone waits for, and work that takes what is left.

## Design

### 1. Two layers, two roles

The **machine layer** knows machines: registry, cloud providers, create, start, stop, delete, tailnet, images, cost. The
**job layer** knows jobs: queue, placement, growth, report. Jobs run on workers only.

- **Roles are told apart by labels from the first machine made.** A worker's cloud resources (instance, disk, address) carry
  `devcloud-pool` and `devcloud-role=worker` and never the key `devcloud`. Every copy of the present driver and reaper,
  installed ones included, selects its resources by the presence of the key `devcloud`, deletes what outlived a lease, and
  asks GCE to *delete* a reclaimed Spot machine. A worker must be invisible to all of that: it is stopped when reclaimed and
  its disk is kept.
- An agent host is never Spot and never a place for pool jobs. A worker never receives the host's seed, configuration or
  credentials.
- ci-kit's runner pool and the secrets guard are untouched. MAWS's CI on the mini keeps its present precedence.

### 2. A job

Moving a job is only safe if the tool knows what it depends on: a build on one machine and its tests on another can pass
against yesterday's program. So a job is exactly one of:

| Kind | Depends on | Where it may go |
|---|---|---|
| self-contained | a source state | any machine that satisfies its needs |
| consumer | a source state, and named outputs of an earlier job that succeeded | any such machine; the outputs are copied there, machine to machine |
| continuation | the workspace an earlier job left | that machine only; it shows why it waits |

- The source state is fixed when the job is submitted. Later edits in the worktree never reach it, and the job's record names
  the state, so "what did this run test" has an answer.
- A command that needs a build tree it does not name would otherwise pass or fail by accident, so a job's record says whether
  its workspace was fresh or reused, and of which job.
- A workspace belongs to one job at a time. A second job of the same worktree gets another directory. Workspaces are reused
  for their build trees; moving between them is cheap once the compiler cache is warm (a second checkout: 14 s, against 250 s
  cold on 48 processors).
- **Accepted means durable.** `run` reports a job id only once the coordinator holds the job and its source state on disk.
  From then on the job depends on nothing on the submitting Mac.
- Without figures a job takes what the same job (project and name, or command) used before, plus a margin; with no history, a
  stated default. After every run the tool says what it used beside what it asked. Observed: limits declared five times too
  high are the main reason lines look longer than they are.

**How the source state travels** is Unknown U1 below.

### 3. One queue, one record

A job waits for the pool, not for a machine. One coordinator keeps the durable record of jobs, grants and machine changes and
makes every placement decision. Every runner makes the final check that the job fits on its machine now, starts it, enforces
its limits and measures it. Runners call out to the coordinator; nothing connects to a Mac. The weighed alternative, a job that
queues on several machines and withdraws the rest when one starts it, can start a job twice, empties several machines for
one exclusive job, and leaves nobody to decide on starting machines.

- The coordinator runs on a small on-demand cloud machine of its own **[P]**, not on the mini, which runs measured jobs and
  sits on a home network that build machines should not reach. It may manage this pool's machines and holds no personal
  secret.
- When it is away, running jobs go on and keep their results; new starts stop until it is back.
- A runner that doesn't answer is **unknown**, never dead.

**The states of a job.** Every implementation of the core, bought or built, must map onto these; the names are what `ps`,
`--json` and the report show.

| State | Entered when | Leaves to |
|---|---|---|
| `queued` | the coordinator has committed the job and its source state | `granted`, `cancelled` |
| `granted` | the coordinator has committed (job, attempt, machine) before telling the machine | `running`; back to `queued` when the runner declines or never took it |
| `running` | the runner has committed the attempt on its own disk, before the command's first process | `finished`, `cancelled`, `unknown` |
| `unknown` | the runner stopped answering while `granted` or `running` | whatever the runner reports when it returns; `lost` when the loss is confirmed |
| `finished` | the runner has committed the exit status, limits hit and use, then the coordinator | final |
| `cancelled` | before a start: at once; after: when the runner confirms the processes are gone | final |
| `lost` | the loss is confirmed and the job is not to be rerun | final |

Rules that keep a job from running twice or losing its result:

1. A runner starts an attempt only from a grant naming it, records the start before the first process, and refuses an attempt
   it has a record of. A repeated or late grant is therefore harmless.
2. A new attempt exists only after the old one is known to be over: the runner says so, or the cloud says the machine is
   stopped, deleted or has booted anew since the grant. Silence, however long, is not such evidence.
3. A grant withdrawn while its machine is unreachable stays `unknown` until rule 2 settles it. A cancel in that state is
   remembered and delivered.
4. After a confirmed loss (a reclaim, a crash) a job is run again by itself, unless it was submitted with `--once` or its
   workspace was the thing lost, in which case it ends as `lost` with that reason. A rerun is shown as one.
5. A result is kept on the worker until the coordinator has it. The exit status, use and log go to the coordinator; outputs
   stay on the worker. A machine is not deleted while an output it holds is named by a waiting job or is within its
   retention **[P: 3 days]**, unless that output was copied elsewhere first.
6. A job whose command ended on its own is never rerun, whatever its exit status.

### 4. Placement

- **The aim is the earliest useful result, not the earliest start.** Waiting 20 s for a machine that has the build beats a
  four-minute rebuild elsewhere.
- Placement and the runner's final check count the load a machine really has, whoever makes it: other projects' work, a
  session's ssh, a gate run. Declared figures bound what a job may take; they are not taken for what it uses once it runs
  **[P]** (half of Palladion's GPU jobs last under half a minute and the card is a quarter busy; a predecessor that went from
  declared to measured use put ten jobs on a card that held three).
- **Order.** Foreground in order of arrival, with these exceptions **[P]**: a job that needs little does not take the only
  machine that can serve another waiting job; an old large request gains priority until it cannot be starved; short jobs go
  first within a bounded share; one machine is emptied for an exclusive job, and jobs short enough to end before it is empty
  fill it meanwhile.
- **Deadlines need nobody.** `--first <duration> --why <text>` puts a project's jobs ahead of other foreground work for a
  stated time, never interrupting what runs. A project has one such window at a time, it ends by itself, and `top` and
  `report` name it with its reason **[P]**. Observed: without it every deadline becomes a request to a person or a managing
  session, some thirty in a day. The bound is that a project's urgent work competes with itself.
- No clock bookings. `--alone` waits for its turn and then has the machine, of one kind when a kind is named, so that timings
  compare. `hold <machine>` is for measuring by hand and ends by itself when unused.
- Background work takes what is left and stands aside for foreground.
- On Linux a job runs inside its own limits, so an overrun of memory ends that job alone, and the record says that this is
  what happened. macOS has no such enforcement: there the runner measures, and ends a job that exceeds its figure.
- A GPU fault ends everybody's work on that card and cannot be contained. So a program not yet seen to run clean on a card is
  the case to be careful with, not a list of names: a job may say it is `--risky` and then runs alone on its GPU; a job whose own process a
  fault names is ended, and that program runs alone until it has run clean.
- **Local rules hold where they exist.** A runner asks its machine's own rule before a start (the mini's queue, a merge check,
  a timed run under another project's lock) and waits when told to. No second queue beside the pool's decides anything on a
  machine once that machine has moved over.
- **Every waiting job has one reason and one estimate at all times**, in the terms of the person asking: which resource, on
  which machine, held by which job, expected free when. A reason that the tool cannot give is a defect of the tool.

### 5. Growing and shrinking

No money limit and no approval. In their place, rules that stop runaway, each binding:

- A new machine must answer waiting foreground work that neither the running nor the starting machines can take in time.
  Background work, a continuation, and a request no machine kind could satisfy never start one; the last is refused at
  submission.
- The intent to create is committed before the request is sent, and the machine carries the intent's id as a label. An unclear
  answer is resolved by looking for that label before another request is made.
- A kind of machine that fails to come up several times is paused, with one try now and then.
- A separate check removes managed machines the record doesn't know, also while the coordinator is away. It runs elsewhere
  than the coordinator. Not knowing is not proof: a machine it cannot show to be unknown is stopped, not deleted.
- A worker that has neither work nor a coordinator for a stated time stops itself, where it may be stopped.
- Per machine: may it be started, stopped, deleted. Some machines cannot start again at present; the default for a machine
  the tool did not create is no to all three.
- A machine with someone connected or a hold on it is not stopped.

A stopped machine is started first, then Spot in several zones, then on-demand **[P]**. Machines stop after some idle minutes;
extra ones are deleted after an unused day, subject to rule 5 of §3. Growth draws only on the machine kinds the profile lists.
An agent can also ask by hand: `devcloud up --kind …`, or `devcloud add <ssh address>` for a machine that exists. The cloud's
quotas remain a ceiling. Prepaid services stop at their credit; buying credit and opening accounts stay the person's.

### 6. Registry: private profile, public mechanism

- The person's private profile names accounts, machine kinds and machines, and per machine who may use it (all projects, named
  ones, none) and the three permissions above. This repository names none of them: no address, project id, account or machine
  alias in code, tests, docs, commits or pull requests.
- A repository's `devenv/` says how to prepare a machine for it, what to cache and which outputs come back. It never names a
  machine or a kind, so that a repository's file cannot steer spending or pick a machine. (`devenv/host.toml`, which does name
  a type, belongs to the agent role and goes with phase 5.)
- Live state (up, load, memory, disk, GPU, what runs) comes from runners and the cloud, never from a hand-kept file.
- The MacBook is listed and takes no jobs.

### 7. Trust

- A worker runs code of any project allowed on it. Assume a job can read what its machine's job user can read. So a worker
  holds only its own runner credential, which speaks for that machine alone: it cannot submit, see other machines' jobs or
  change machines.
- Workers join the tailnet under a tag of their own that may not open connections to the Macs or to agent hosts. This needs a
  change of the tailnet's access rules, which is the person's yes. Until it is made no worker joins.
- The coordinator is not reachable from the open internet without authentication, and accepts submissions only from the
  person's machines.
- A machine that can't join the tailnet keeps a route of its own and is still a worker when it can call out.
- Machine-to-machine copies of outputs are read-only for the taker and limited to the outputs directory.

### 8. Working on a machine by hand

Not everything is a job, and this must stay as easy as it is. Any agent may ssh to any machine its project may use, by its pool
name, and `devcloud machines` tells it which there are, with size, load, GPU and what runs. Two forms:

- `devcloud ssh <machine>`, or plain ssh: for looking, copying and small things, inside a small share of the machine.
- `devcloud shell --cores 8 --gb 16 [--gpu] [--on <machine>]`: an ordinary job whose command is a shell, so that the pool knows
  the room is taken. It ends when closed or after a while unused.

### 9. Seeing it

- `top`: machines with size, Spot or not, load, memory, GPU, what runs; what waits, why, and until when.
- `report`: cost per machine, project and session; hours on without foreground work; time jobs waited although a machine had
  room, with that machine named; asked against used; failed starts; disks and addresses of stopped machines. The waste
  figures come from the record of decisions and real load, not from the scheduler's opinion of itself, so that a placement
  mistake shows.
- An agent whose job causes waste is told in the output of that job. A short weekly summary goes to the person.
- Everything has `--json` with stable keys; a page is later work (MAWS #1293) and reads that.

### 10. The command

    devcloud run [--cores N --gb N --gpu | --alone] [--on <machine|kind>] [--after <job>[:<path>]] [--in <job>]
                 [--limit <duration>] [--out <path>] [--name <text>] [--background] [--detach] [--once] -- <command>
    devcloud ps | logs <job> | get <job>[:<path>] | cancel <job> | top | report | machines
    devcloud ssh <machine> | shell … | hold <machine>
    devcloud up --kind … | add <address>          # phase 2

`run` streams the job's output and exits with its status, like ssh; a dropped connection or Ctrl-C leaves the job running and
says how to come back; `--detach` prints the id. Exit statuses of the tool's own are kept apart from the command's **[P]**.
Flag names other than those in the approved design's examples are **[P]**. The verbs of a host (`status`, `lease`, …) and
`devcloud vm` keep working until phase 5.

### Design reasoning, advisory

- Source as git objects: a snapshot commit made through a temporary index holds tracked and untracked files without touching
  the worktree, is named by content, sends only what the coordinator lacks, and checks out into an existing workspace changing
  only the files that differ, so build tools rebuild little. Palladion has 7,000 files and 614 MB of history; the coordinator
  needs the history once.
- Tailnet identity (`tailscale whois`) can authenticate submissions without a token on the Macs.
- One connection per command from a loaded MacBook is the cost to design against (2.7 to 14 s per ssh at a load above 100). A
  waiting `run` holds one connection; no loop of looks.
- Of Palladion's 3,800 recorded GPU jobs, half take under 30 s, so seconds of scheduling delay are a large share of a job.
- New Linux workers want TCP BBR (0.07 against 3.7 MB/s to the Mac on a lossy path) and a cap on user memory below the
  machine's (a machine lost its network after the kernel ran out).
- A build tree is about 10.6 GB, 9.6 of it linked executables; nobody deletes them. Outputs named by the consumer are a few of
  them. Trees go when a disk fills, least recently used first, never one in use.
- A compiler cache shared between machines only if measurements ask for it: it needs a credential on every worker.
- The coordinator's record is small. Moving it is copying a file, so where it runs is not a lasting decision.

### Empirical unknowns

**U1. How the source state travels, and whether submission from the loaded MacBook over the tailnet is quick.** Measure on the
MacBook as it is, with a load above 100: git objects against the predecessor's content sync, each for an unchanged tree, a
one-file edit and a worktree never sent; the submission itself over one HTTP request against one ssh; whether the path is
direct or relayed, and its throughput. Pass: acceptance of a small edit within 5 s at the 95th percentile. The faster one is
taken; within 20% of each other, git objects, because they name the state. If the tailnet itself is what fails the bar,
submission goes over authenticated TLS instead.

**U2. HTCondor as the matching core.** It is the one candidate that covers Linux and macOS, divides machines by request and has
a durable queue. Two facts to weigh: its project publishes no macOS build for Apple silicon (conda-forge does, one series
behind), and its matching runs in cycles. The trial runs real daemons on Linux machines of our own and on the mini. It is
adopted only if **all** of these hold with HTCondor making the decision, that is, with no code of ours that chooses a machine
or keeps its own account of what is free:

| | Must show |
|---|---|
| a | workspaces: prefers the machine with the build for a bounded time, then goes elsewhere; one job at a time in one |
| b | exclusive: one machine is emptied, short jobs fill it meanwhile, and a steady stream of small jobs does not starve it |
| c | sharing: more jobs on a GPU and on processors as measured use shows room, and load it did not start is counted |
| d | local rules: a start waits for the machine's own rule and the job may go elsewhere meanwhile |
| e | §3's rules: coordinator killed and network cut in every state, no second start without confirmed loss, no lost result |
| f | the reason and estimate of a wait, in §4's terms, from its own data |
| g | from submission to start within 3 s at the median on a pool with room |
| h | on macOS without Rosetta, as a plain user |

Not adopted if any fails: the core is then ours, starting from the predecessor's queue rules, with the states of §3. A partial
pass is not a compromise to build around, since two systems that both think they decide are the thing to avoid.

**U3. Tailnet isolation of workers.** With the changed access rules: from a worker, no port of either Mac or of an agent host
opens; from a Mac, ssh to the worker works. Needs the person's yes for the rules.

**U4. A worker without root and without inbound connections** (a rented GPU pod of some hours): can the runner hold jobs there,
with measurement standing in for enforced limits? Decides whether such a machine is in phase 1 or later.

## Phases

### Phase 0 — Trials
Ends U1 to U4. The product is the verdicts, written here; code is kept only where phase 1 takes it. Trial machines are made on
the devcloud accounts, labeled, and deleted the same day.

### Phase 1 — First release
Untimed GPU jobs over the suitable GPU machines and self-contained builds on two processor machines, with `run`, `ps`, `logs`,
`get`, `cancel`, `machines`, `ssh` and `top` with the reason for each wait. Machines are added by hand; nothing is created,
started, stopped or deleted. It binds the record's schema, the runner protocol and §3's states, so it gets its own
`review-code` checkpoint before real jobs go through it. A machine moves over when its present line is empty, and goes back by
stopping the runner.

### Phase 2 — Growth, shrinking, reruns, cost
§5 and `report`. The first phase that spends money by itself, so the runaway rules are tested against a provider that lies,
times out and answers late before a real one.

### Phase 3 — All of Palladion's machines
`--alone`, `hold`, timed runs of one kind; the predecessor's lines are retired machine by machine.

### Phase 4 — The mini and the other projects
The runner on macOS behind the mini's own rules; other repositories' `devenv/`.

### Phase 5 — Agent hosts on the machine layer
`devcloud vm` becomes the `agent` role; the old driver goes once nothing it made is left. Migration is additive first: a host
made by the old driver is served until it is gone.

## Scope boundaries

ci-kit's runner pool, the secrets guard, a web page, moving sessions between machines, a queue with several coordinators, and
running untrusted people's jobs are outside this work.

Not adopted: SkyPilot pools give a worker to one job; dstack needs Linux with Docker; Slurm and HyperQueue have no official
macOS support; Nomad and Buildkite leave the mixed shared and exclusive admission to us.

## Acceptance & Verification

The purpose, over a week of Palladion's real work once phase 3 is in:

1. No foreground job waits more than a minute while a machine with room would finish it sooner, by `devcloud report`.
2. Nobody tells another session where to run, and no deadline is a request to a session.
3. The cost report agrees with the bill for managed machines within 5% (phase 2 onward).
4. 30 minutes after the last job, only disks, reserved addresses and the coordinator cost money (phase 2 onward).
5. Killing the coordinator or cutting a worker off never runs a job twice and never loses a result.

The first release:

6. In a MacBook worktree with an uncommitted edit, `devcloud run --cores 8 --gb 16 -- '<build and test>'` prints an id, streams
   the output and exits with the command's status. A file changed right after the id appears is not in what ran.
7. The Mac's network is cut after the id appears; the job ends as it would have, and `devcloud logs <id>` later shows all of it.
8. `devcloud run --gpu --after <id>:<path> -- <path> …` runs the very bytes the build made, on another machine.
9. With two GPU machines and more GPU jobs than one holds, no job waits while the other has room. `top` names, for each that
   waits, the resource, its holder and a time; checked against cases set up to have a known reason (no GPU free, no memory,
   a local rule, an unreachable machine, a workspace in use, load from outside the pool).
10. A job that writes a line to a file at its start leaves exactly one line in each of these: coordinator killed and restarted,
    runner killed and restarted, worker cut off for ten minutes, in each of `granted` and `running`; the exit status and the
    whole log arrive in every case. A fault test drives these at random points, not only at chosen ones.
11. A job that takes more memory than it asked for ends alone, says so, and its neighbours finish.
12. The current driver's `ls`, reaper and `down`, run against the account, neither list nor touch a worker.
13. Two days of Palladion's untimed GPU work and builds go through it by the sessions' own choice; what they still do by hand,
    and why, is written in Outcomes.

For generality, one repository that is not Palladion runs its own suite through the pool from its `devenv/` in phase 4, picked
once phase 3 is done, by which demands differ most from Palladion's (language, length of jobs, no GPU).

**Verification call.** One architectural review of this spec (`doperpowers:adversarial-reviewer`), then `doperpowers:review-code`
at `high` for each phase's branch, since a missed defect runs a job twice, loses a result or spends money unattended.

## Outcomes & Retrospective

Pending.
