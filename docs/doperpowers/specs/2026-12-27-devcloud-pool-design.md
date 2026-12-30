# devcloud pool — jobs go to machines, and the pool grows and shrinks with them

**Baseline.** The design the person approved on 2026-12-26. The machines agents live on stay with
`2026-10-21-devcloud-vm-driver-design.md` and `2026-10-15-devcloud-design.md`; the pool lists them and tells what they cost. **[P]** marks a provisional choice execution may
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
- [x] (2026-12-27) Architectural review folded.
- [x] (2026-12-27) Phase 0, U1 and U2: source travels as git objects over the tailnet; HTCondor is not the core.
- [x] (2026-12-27) Phase 0, U3: the person approved the access rules; workers are isolated.
- [x] (2026-12-27) Phase 0, U4: a pod without root waits for a later phase.
- [x] (2026-12-27) Phase 1 built (coordinator, planner, runner, client), one review at high with its fixes.
- [x] (2026-12-27) The coordinator has its machine; its record is copied to an always-on Mac every minute.
- [x] (2026-12-27) Phase 1: first release (devcloud 0.21.1).
- [x] (2026-12-27) Phase 2: growth, shrinking, reruns, cost, `report` (devcloud 0.22.0), tried on real accounts of Hetzner
      and Google.
- [x] (2026-12-27) The pool takes jobs of two projects and makes machines for them (devcloud 0.23).
- [x] (2026-12-27) GPU jobs of two projects ran through the pool: suites side by side on one card with binaries built elsewhere, a fault
      made on purpose seen and blamed rightly (acceptance 8; 9 with one card so far).
- [x] (2026-12-27) `devcloud ssh` from every host by the coordinator's signature; a machine that keeps its owner's work takes jobs that
      stand still while that work needs it (devcloud 0.25.0).
- [x] (2026-12-28) Copies between machines no longer hold the GPU line: compressed, over larger windows, and kept on the coordinator's disk
      when a machine is short of room (devcloud 0.26.11).
- [x] (2026-12-28) One store of compiled files for the pool's machines (devcloud 0.26.12): 59% of the objects compiled in six hours had been
      compiled on another machine. The access rules let workers reach its port since the 28th.
- [x] (2026-12-28) Phase 3: all of Palladion's machines are in the pool whole, both GPU machines too; what is left of the older line is its
      landings' lock on two of them. Acceptance 9 with two cards: in the first hour 63 GPU jobs ran, and no waiting one could have ended
      sooner on the other card. Left to see: the GPU machines' first stop after idle minutes, and two days of use (acceptance 13).
- [x] (2026-12-28) Generality: a TypeScript repository with 28,000 short tests and no GPU ran its whole suite through the pool in under six
      minutes, prepared by two files of its own in `devenv/`. What it lacked was the machines', not the pool's: a newer git and zsh.
- [x] (2026-12-29) All four GPU machines are in, and each may be started and stopped by the pool except one that couldn't come back. New
      machines are asked for in the cheapest place first (devcloud 0.29 to 0.31).
- [x] (2026-12-29) The account that pays most of the machines was closed for some days: nothing is let go that would not come back, one that is off
      is started to see whether the cloud is paid again, and a hold a person sets outlasts the cloud's own answers (devcloud 0.31.2).
- [x] (2026-12-29) Phase 4: the mini keeps its own line, where other people's jobs and Palladion's landings stand too, and the pool's jobs stand
      in it (devcloud 0.32): the pool brings the checkout and the results, the line alone says whose turn it is. A place counts from the
      submission, since a job that follows another's checkout reaches the line only when that has ended. A package of Palladion was built there and its Metal
      tests passed in the same checkout, and a whole build went through. More Macs are the person's decision, and for now it is no.
- [ ] Phase 4, the rest: other repositories' `devenv/`, as their sessions come to the pool. Five besides Palladion have used it.
- [x] (2026-12-28) Phase 5, as the person chose it: agent hosts stay with `devcloud vm`, and `machines`, `report` and the daily line show them.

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
- **Incarnation**: one life of a runner: its machine's boot and the store its runner keeps.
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
- An agent host is never a place for pool jobs, and never Spot unless its owner says so (`devcloud vm up --spot`). A worker never receives the host's seed, configuration or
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
- **What a job depends on cannot change under it.** Named outputs are kept apart from the workspace, unchanging, under the
  attempt that made them, so a later job in that workspace cannot replace them. A continuation names the workspace *as its
  job left it*: it is reserved while the continuation waits, and if another job has used it since, the continuation ends with
  that reason. What cannot be had (a machine that may not start, a retention that ran out) is said, never waited for without
  end and never replaced by something else.
- **Accepted means durable.** `run` reports a job id only once the coordinator holds the job and its source state on disk.
  From then on the job depends on nothing on the submitting Mac. The submission carries a key chosen before it is sent, and
  the same key returns the same job, so an answer lost on the way does not make two jobs.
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

**The states of a job.** The names are what `ps`, `--json` and the report show.

| State | Entered when | Leaves to |
|---|---|---|
| `queued` | the coordinator has committed the job and its source state | `granted`, `cancelled` |
| `granted` | the coordinator has committed (job, attempt, machine, incarnation), before telling the machine | `running`; `queued` once the grant is fenced (rule 1); `unknown` |
| `running` | the runner has committed the attempt on its own disk, before the command's first process | `finished`, `cancelled`, `unknown` |
| `unknown` | the runner stopped answering while `granted` or `running` | whatever the runner reports when it returns; `queued` or `lost` once the loss is confirmed (rule 3) |
| `finished` | the job's end is committed on the worker, then at the coordinator | final |
| `cancelled` | before a grant: at once; after: when the grant is fenced or the processes are gone | final |
| `lost` | the loss is confirmed and the job is not to be run again | final, but a result that turns up later is attached |

Rules that keep a job from running twice or losing its result:

1. **A grant is fenced before it is given away.** It is good for one incarnation of one runner, which starts an attempt only from
   it and starts it once. The coordinator gives the job to another machine, or calls a cancel done, only when that runner has
   durably refused the attempt, or when its incarnation is over. "I have no record of it", a timer and silence are no fence: the
   grant may still be on its way.
2. **The job's end does not hang on the runner's life.** The command runs under a supervisor of its own that outlives the
   runner and commits exit status, limits hit and use on disk itself. A runner that comes back finds each attempt either never
   launched, which it may then launch, or launched, which it takes up.
3. **A loss is confirmed** when the cloud says the machine is stopped, deleted or has booted anew since the grant. That proves
   the attempt no longer runs, not that it failed: its result may lie on the disk. After a confirmed loss a job is run again by
   itself, and the record says so and that the first end is not known. With `--once`, after a cancel, or when its workspace was
   the thing lost, it is not run again: it ends as `cancelled` or `lost`. Until phase 2 nothing is rerun: it ends as `lost`.
4. A job whose end the coordinator knows is never rerun, whatever its exit status.
5. A result is kept on the worker until the coordinator has it, and for 7 days after **[P]**. The exit status, use and log go to the
   coordinator; outputs stay on the worker. A machine is not deleted while it holds a result not delivered, or an output that
   a waiting job names or that is within its retention **[P: 3 days]**, unless that output was copied elsewhere first.

**The record survives the coordinator's machine.** It is copied elsewhere all the time **[P]**. A coordinator that starts from
anything but its own intact disk begins a new generation (runners refuse a lower one, so there is one writer) and first
*recovers*: it grants, creates, stops and deletes nothing until every runner the record or the clouds show has reported its
attempts and results, or is confirmed lost. A job accepted after the last copy is gone and its id is answered with "not known",
never with a guess.

### 4. Placement

- **The aim is the earliest useful result, not the earliest start.** Waiting 20 s for a machine that has the build beats a
  four-minute rebuild elsewhere.
- **What an input costs to bring counts as waiting** **[P: 20 minutes for a dollar]**: a job goes where its inputs lie, or near, unless it would end so much
  later there. Google bills $0.02 to $0.12 a GB; six GB from one of its networks to another cost as much as an hour of a machine with 48 processors. Until 28 December only the time to
  copy counted, and copies and outputs sent away were half of the bill.
- Placement and the runner's final check count the load a machine really has, whoever makes it: other projects' work, a
  session's ssh, a gate run. Declared figures bound what a job may take; for processors and a GPU's time
  they are not taken for what it uses once it runs **[P]** (half of Palladion's GPU jobs last under half a minute and the card is a quarter busy; a predecessor that went from
  declared to measured use put ten jobs on a card that held three).
- **A claim is a limit, not a purchase.** What is kept for a job is what the record says of jobs like it: the sum of these stays below a
  machine's memory less a reserve for the system. Until 27 December the limits themselves had to fit, since two jobs within
  their limits can peak together; the record then showed Palladion's jobs at a tenth of their claims at the median and two
  thirds at the 95th percentile, and machines were made for claims. A job may take what is free beyond its share, also where
  that is kept for others, since most never use it. Where a machine then runs short, one job ends and runs again with its whole claim kept, once at
  most: a background job first, else one that has outgrown its share, the latest begun. (Until the same day the one that
  outgrew its share always paid, at once: twelve did in an hour, one after 36 minutes and one with 150 GB free on its
  machine.) What is left even then lets a job go beyond its claim, up to three times: ending it helps nobody while
  memory is free (eight ended so in two hours, each to be found and sent again by its session). Such a job is the first to end when the
  machine runs short, and for good. A foreground job within its share is never touched. A job that may not be started twice has its whole claim kept from the start.
  A card's memory is kept the same way, with room beside it for half of what any one job there may still take until its claim. With room for all
  of it (until 28 December) two cards had 3 to 7 of their 22 GB in use at the median while sixty jobs waited up to three hours; that day's jobs planned again
  waited 10 minutes at the mean with half and 18 with all, and the cards were overfull no longer. A program whose allocation fails within its claim ends
  like a failed test. So the runner notes when a card had less left than a job's claim, and such a job is run again, once and with all of its claim kept,
  if its output says that it got no memory; if it says nothing of the kind, the job's last line says how short the card was. Beside a job that may not run
  twice the room stays whole.
- **Order.** Foreground in order of arrival, with these exceptions **[P]**: a job that needs little does not take the only
  machine that can serve another waiting job; an old large request gains priority until it cannot be starved; a look goes first
  (small, `--limit` of five minutes at most, one of a session at a time; before whom a machine is kept free for only once it has waited ten minutes itself, and for 45 minutes at most: on 28 December 29 such GPU
  jobs, half a minute each, waited 100 minutes at the median, and who changes a line and looks again has nothing else to do meanwhile); one machine is emptied for an exclusive job, and jobs short enough to end before it is empty
  fill it meanwhile. A waiting job stays with the machine that is kept free for it.
- **Deadlines need nobody.** `--first <duration> --why <text>` puts a project's jobs ahead of other foreground work for a
  stated time, never interrupting what runs. A project has one such window at a time, it ends by itself, and `top` and
  `report` name it with its reason **[P]**. Observed: without it every deadline becomes a request to a person or a managing
  session, some thirty in a day. The bound is that a project's urgent work competes with itself.
  Where nearly all that waits is one project's, a window moves nothing: `devcloud first <job>…` puts single jobs before all
  others, with what they wait for, for the few that many others' work stands behind. Anybody may, and everybody sees who did
  and why.
- No clock bookings. `--alone` waits for its turn and then has the machine, of one kind when a kind is named, so that timings
  compare. `hold <machine>` is for measuring by hand and ends by itself when unused: it is a job that runs alone there and does
  nothing but look whether the machine is used.
- Background work takes what is left and stands aside for foreground: its processors count as free for foreground, its memory
  does not. Among each other background jobs do not share processors: one starts where as many as it asks for are idle, and
  one that stands in line for them counts in full. (By what they used under each other's pressure each seemed to need next to nothing, so
  that nine ran at a tenth of their speed and held the memory that foreground jobs waited for.)
- On Linux a job runs inside its own limits, so an overrun of memory ends that job alone, and the record says that this is
  what happened. macOS has no such enforcement: there the runner measures, and ends a job that exceeds its figure.
- A GPU fault ends the job whose program caused it, by the process that the driver names. The others on the card go on: of the
  seven context switch timeouts of 27 December 2026, all of one program, none ended a neighbour, three of them beside the same two jobs.
  So a job not yet seen to run clean shares its card like any other. (Until then such jobs, `--risky`, had the card alone, one after the
  other: seventeen of them kept seventy others waiting beside an idle machine.)
- **A machine has one queue.** While it belongs to the pool, the runner holds the predecessor's whole-machine lock there, so an
  older checkout waits instead of running beside it. The machine changes hands in either direction only when nothing of the
  side that gives it up runs or is granted.
- **Local rules hold where they exist.** A runner asks its machine's own rule before a start (the mini's queue, a merge check,
  a timed run under another project's lock) and waits when told to.
- **Every waiting job has one reason and one estimate at all times**, in the terms of the person asking: which resource, on
  which machine, held by which job, expected free when. A reason that the tool cannot give is a defect of the tool.

### 5. Growing and shrinking

No money limit and no approval. In their place, rules that stop runaway, each binding:

- A new machine must answer waiting work that neither the running nor the starting machines can take in time. For background
  work there is one at work at a time, only while no foreground work asks for one, and only for a job that has waited two hours; a stopped machine that has a waiting job's
  input is started whoever asks. (Until 27 December it started none; hundreds of
  core-hours of renders that nobody waits for by the minute showed that they would then never run.) A continuation and a request
  no machine kind could satisfy never start one; the latter is refused at submission.
- The intent to create is committed before the request is sent, and the machine's name and label carry the intent's id. An
  unclear answer is not a failure, and a listing without the machine is not either: until the cloud has said that the request
  failed or the machine is found, its capacity counts as starting, and only a request that cannot make a second machine (the
  same name in the same place) may be repeated.
- A kind of machine that fails to come up several times is paused, with one try now and then.
- A separate check removes managed machines the record doesn't know, also while the coordinator is away. It runs elsewhere, from
  the last copy of the record, and acts only on proof: the machine carries the pool's labels, may be deleted, and was made before
  that copy, which does not have it. A copy too old to tell is a reason to leave the machine alone.
- A worker without a coordinator for a stated time stops itself if it may be stopped, and only when its own runner
  knows of no job, undelivered result, hold or connection.
- Per machine: may it be started, stopped, deleted. Some machines cannot start again at present; the default for a machine
  the tool did not create is no to all three.
- A machine with someone connected or a hold on it is not stopped.

A stopped machine is started first, then Spot in several zones, then on-demand, each time the cheapest zone first by the cloud's own
price list: on 29 December the same machine cost 0.40 to 1.02 dollars an hour, by region. Machines stop after some idle minutes; extra ones
are deleted after an unused day, subject to rule 5 of §3. Where a stopped machine is billed in full (Hetzner), idle means
deleted, after its outputs in retention were copied away. Growth draws only on the machine kinds the profile lists for the
project whose job waits, and so does a request by hand. An agent can also ask by hand: `devcloud up --kind …`, or `devcloud add <ssh address>` for a machine that exists. The cloud's
quotas remain a ceiling. Prepaid services stop at their credit; buying credit and opening accounts stay the person's.

### 6. Registry: private profile, public mechanism

- The person's private profile names accounts, the machine kinds each project may grow into, and machines: per machine
  its owner, who may use it (all projects, named ones, none) and the three permissions above. This repository names none of them: no address, project id, account or machine
  alias in code, tests, docs, commits or pull requests.
- A repository's `devenv/` says how to prepare a machine for it, what to cache and which outputs come back. It never names a
  machine or a kind, so that a repository's file cannot steer spending or pick a machine. (`devenv/host.toml`, which does name
  a type, is for agent hosts alone.)
- Live state (up, load, memory, disk, GPU, what runs) comes from runners and the cloud, never from a hand-kept file.
- The MacBook is listed and takes no jobs.

### 7. Trust

- A worker runs code of any project allowed on it. Assume a job can read what its machine's job user can read. So a worker
  holds only its own runner credential, which speaks for that machine alone: it cannot submit, see other machines' jobs or
  change machines.
- Workers join the tailnet under a tag of their own that may not open connections to the Macs or to agent hosts. This needs a
  change of the tailnet's access rules, which is the person's yes. Until it is made no worker joins.
- The coordinator is not reachable from the open internet without authentication, and accepts submissions only from the
  person's machines. Which project a job belongs to is what the submitting session says: among the person's own sessions the
  project rules keep order, they are not a wall.
- The mini is a worker and a submitter at once. A job there can do what a session there can do today, no more is claimed, and
  so only the person's own projects run there.
- The worker tag is not `tag:devcloud`, whose nodes the present driver removes by name.
- A machine that can't join the tailnet keeps a route of its own and is still a worker when it can call out.
- A machine-to-machine copy reads one named output of one job, for the job that names it, by the coordinator's leave.

### 8. Working on a machine by hand

Not everything is a job, and this must stay as easy as it is. Any agent may ssh to any machine its project may use, by its pool
name, and `devcloud machines` tells it which there are, with size, load, GPU and what runs. Two forms:

- `devcloud ssh <machine>`, or plain ssh: for looking, copying and small things, inside a small share of the machine. It is the same
  on every host and needs no key of the person's there: the host makes a key of its own, the coordinator signs it for that one
  machine and an hour, and the runner has the machine let in what the coordinator signed. That gives a host nothing it lacked, since its jobs run as
  the same user; no key is copied from host to host, and one whose token is taken away gets no further. Where a machine
  is off, or its address is not reached from the host, the person's own ssh settings are used as before.
- `devcloud shell --cores 8 --gb 16 [--gpu] [--on <machine>]`: an ordinary job whose command is a shell, so that the pool knows
  the room is taken. It ends when closed or after a while unused. Not built until somebody misses it: agents work by single commands, which
  `run --in <job>` and, for a whole machine, `hold` with `devcloud ssh` already cover.

### 9. Seeing it

- `top`: machines with size, Spot or not, load, memory, GPU, what runs; what waits, why, and until when.
- `report`: cost per machine, project and session; hours on without foreground work; time jobs waited although a machine had
  room, with that machine named; asked against used; failed starts; disks and addresses of stopped machines. The waste
  figures compare each job's real end with what the other machines, by their recorded load, transfers and build trees, would
  have given, so that a placement mistake shows and a warm machine worth waiting for does not count as one.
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

- The runner asks the coordinator for work over a held request, so nothing connects to a worker, and a start costs one round trip.
  Half of the recorded GPU jobs take under 30 s, so this delay is worth keeping under a second.
- Linux: one transient systemd unit per attempt gives the limits, the measurement and the supervisor in one. macOS: a small
  supervisor process per attempt.
- The coordinator is one Python process over SQLite. The placement decision is a pure function of the record and the machines'
  last reports, so that it can be replayed against recorded days.
- Tailnet identity (`tailscale whois`) can authenticate submissions without a token on the Macs.
- One connection per command from a loaded MacBook is the cost to design against (2.7 to 14 s per ssh at a load above 100). A
  waiting `run` holds one connection; no loop of looks.
- New Linux workers want TCP BBR (0.07 against 3.7 MB/s to the Mac on a lossy path) and a cap on user memory below the
  machine's (a machine lost its network after the kernel ran out).
- A build tree is about 10.6 GB, 9.6 of it linked executables; nobody deletes them. Outputs named by the consumer are a few of
  them. Trees go when a disk fills, least recently used first, never one in use.
- A compiler cache shared between machines only if measurements ask for it: it needs a credential on every worker.
- The record is small, so where the coordinator runs is not a lasting decision.
- Some networks the Macs use block outgoing port 22; workers' sshd also listens on 443 until they are in the tailnet.

### Empirical unknowns

**U1. How the source state travels: git objects, over the tailnet.** Measured on the MacBook at a load of 250 to 280, against a
coordinator on another continent (direct path, 136 to 250 ms), with Palladion's 7,000 files: from an edit to the source state on
the coordinator's disk, 0.9 s at the median and 2.2 s at the 95th percentile of 15; an unchanged tree 1.2 and 1.6 s. The bar was
5 s. The predecessor's content sync took 16 s at the median for an unchanged tree over an ssh connection
already open; opening one takes 4.2 s. The snapshot is a commit
made through an index of the tool's own, so the worktree and its git state are not touched; it holds tracked and untracked files,
is named by content, and only what the coordinator lacks is sent, in the same request as the job (the worktree furthest
from the main branch, 1,669 commits, is 12.6 MB, once; the path carries about 2 MB/s).

**U2. HTCondor is not the core.** Tried at 26.0.3 on three Linux machines, its cycles set to a second. It prefers a machine with the
build for a bounded time and then goes elsewhere, and it honours a machine's own rule. It fails on three of the eight points that
were set, each needed:

- *An exclusive job.* With a stream of small jobs it never got a machine (its priority does not reserve one). With HTCondor's
  draining turned on it ran, but draining follows a fixed policy and not the waiting job: it emptied the second machine too when
  nobody needed one, and evicted running jobs 45 times. Doing it right takes a program of ours that chooses the machine, which is
  the second decider the trial was to rule out.
- *Apple silicon.* There is no build of its daemons: the project publishes x86-64 only, which needs Rosetta, and conda-forge's
  native package leaves the daemons out.
- *Time to start.* 4.9 s at the median on an idle pool, against 3 s.

The core is therefore ours, with the states of §3 and the predecessor's queue rules as its starting point.

**U3. Tailnet isolation of workers: holds.** The access rules name two tags, `tag:devcloud-worker` and `tag:devcloud-coord`. The person's own
devices and today's hosts reach everything as before; a worker reaches only the coordinator (tcp 8733, and 8734 for what jobs compiled) and other workers' outputs (tcp 8791 to
8799); the coordinator opens nothing. Checked from a new worker: no port of either Mac or of a devcloud host opened, and both Macs reached it. The
rules carry tests of this that Tailscale runs at every change. A machine that is switched off joins as a lasting node, since an ephemeral one is forgotten meanwhile. Workers join with a key made by an OAuth client that can only add machines under the worker tag, the coordinator with one of its own.

**U4. A worker without root and without inbound connections** (a rented GPU pod of some hours). It joins phase 1 only if its
runner reaches the coordinator by itself, outputs reach it from a build machine, a job over its memory figure is ended before
its neighbours suffer, and the pod's end is confirmed from outside, so that its jobs end as `lost` and not `unknown`. Else it
waits for a later phase. **It waits:** nothing outside confirms such a pod's end to the pool yet (phase 2's machine layer will), and its login
needs the person each time. The first release has two other GPU machines to choose from.

## Phases

### Phase 0 — Trials
The product is the verdicts, written here; code is kept only where phase 1 takes it. Trial machines are
labeled and deleted the same day.

### Phase 1 — First release
Untimed GPU jobs over the suitable GPU machines and self-contained builds on two processor machines, with `run`, `ps`, `logs`,
`get`, `cancel`, `machines`, `ssh` and `top` with the reason for each wait. Machines are added by hand; nothing is created,
started, stopped or deleted. It binds the record's schema, the runner protocol and §3's states, so it gets its own
`review-code` checkpoint before real jobs go through it. A machine moves over, and back,
as §4 says.

### Phase 2 — Growth, shrinking, reruns, cost
§5 and `report`. The first phase that spends money by itself, so the runaway rules are tested against a provider that lies,
times out and answers late before a real one.

### Phase 3 — All of Palladion's machines
`--alone`, `hold`, timed runs of one kind; the predecessor's lines are retired machine by machine.

### Phase 4 — The mini and the other projects
The runner on macOS behind the mini's own rules; other repositories' `devenv/`.

### Phase 5 — Agent hosts in the lists and the report
Agent hosts stay with `devcloud vm`; the coordinator only looks at them, so that one command lists every rented machine and one report has what each cost. The approved
design had the driver rebuilt on the machine layer. On 28 December the person dropped that: a host is made by hand a few times a
week, for one agent, with secrets and a lease, and shares with a worker only the calls to the clouds. The rebuild would have replaced a
driver that works, for no gain in use.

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
7. The Mac's network is cut before the answer to a submission arrives: run again with the same key, there is one job. It is cut
   after the id appears; the job ends as it would have, and `devcloud logs <id>` later shows all of it.
8. `devcloud run --gpu --after <id>:<path> -- <path> …` runs the very bytes the build made, on another machine.
9. With two GPU machines and more GPU jobs than one holds, no job waits while the other has room. `top` names, for each that
   waits, the resource, its holder and a time; checked against cases set up to have a known reason (no GPU free, no memory,
   a local rule, an unreachable machine, a workspace in use, load from outside the pool).
10. A job that writes a line to a file at its start leaves exactly one line in each of these: coordinator killed and restarted,
    runner killed and restarted, worker cut off for ten minutes, in each of `granted` and `running`, and at the two narrow
    points (start recorded but nothing launched; command ended but its end not yet reported); a late grant after a refusal; the
    coordinator restored from an older copy. The exit status and the whole log arrive in every case. A fault test drives these
    at random points too.
11. A job that takes more memory than it asked for, and than its machine can spare, ends alone, says so, and its neighbours finish. Jobs that all peak at their
    limits together all finish.
12. The current driver's `ls`, reaper and `down`, run against the account, neither list nor touch a worker.
13. Two days of Palladion's untimed GPU work and builds go through it by the sessions' own choice; what they still do by hand,
    and why, is written in Outcomes.

Growth (phase 2): work beyond what the live machines hold brings a machine up, runs on it, and that machine stops costing
within 30 minutes of the last job, on the bill. Against a provider that lies, times out and answers late, no demand ever has two
machines made for it, and no machine with work is stopped.

For generality, one repository that is not Palladion runs its own suite through the pool from its `devenv/` in phase 4, picked
once phase 3 is done, by which demands differ most from Palladion's (language, length of jobs, no GPU).

**Verification call.** One architectural review of this spec (`doperpowers:adversarial-reviewer`), then `doperpowers:review-code`
at `high` for each phase's branch, since a missed defect runs a job twice, loses a result or spends money unattended.

## Outcomes & Retrospective

Written on 29 December, after the two days of acceptance 13 (27 December 17:00 to 29 December 17:00 UTC).

**What went through it.** 46 sessions of six repositories sent 16,800 jobs, of which 13,200 ran to their end, 2,800 were cancelled and 800 lost (most of
these because the job they waited for had failed), for about $370 at list price. In the first of the two days nine tenths of the GPU
jobs waited over a minute, half of them over half an hour (two cards for forty
sessions); on the second, with up to four cards and half as many such jobs, the median was three minutes. Of the jobs for processors seven in
ten started at once, and the mean wait was five minutes.

**What is still done by hand** (from the commands Palladion's sessions gave in those two days), and why:
- The largest card, rented elsewhere, is not in the pool and has a line of its own.
- Work on the mini, where until today a session made its own checkout. That is what phase 4 replaces.
- A few checkouts on build machines that sessions kept from before the pool, for work that goes back and forth in small steps; `--in` serves the same,
  and 192 jobs failed because a later job had taken the checkout they named.
- Reading files in a job's checkout over ssh while it runs or after it failed. It costs nothing and stays.

**Against the acceptance.**
1. Not met as written: 747 of 13,100 jobs could have ended sooner in room that stood free, on the last day 118 of 3,100. Nearly all come from a wrong guess of how long the
   job before would run, a few from a choice that was wrong when it was made. Better guesses are worth more here than a better rule.
2. Met in ordinary use. While the account was closed, the session that keeps Palladion's machines again told others where to run.
3. Met: for the machines the pool made, the bill of 27 December has $87.51 for processors, memory and disks, the report $88.28 (0.9% more). Of the
   network the report gives an upper bound: on 29 December the machines' own count was within a tenth of what the bill has, at about 1.6 times its cost.
4. Met for the machines the pool made, until the account was closed and nothing was let go any more. Of the GPU machines the stop after idle minutes has still to be seen.
   Machines whose idle time was long had a forgotten connection on them (a loop in some
   session waiting for a file that would never come), which counts as somebody working there.
5 to 12. Met; 5, 10 and 11 by the fault test.
13. This section.

**What it taught.**
- The dear mistake was traffic: jobs' outputs were sent to the coordinator uncompressed and all of them, about $180 in two days, a third of what the machines
  cost. No review and no test saw it, since nothing measured what leaves a cloud. The report does now.
- A safeguard that depends on a stored time has to be looked at again after the system has run on: the hold for the closed account had been
  overwritten by the pool's own bookkeeping within hours.
- Waiting for cards was mended by more cards. Three cleverer rules replayed on the recorded days (jobs that need a machine alone put in a row, emptying
  only one or two machines at a time for them, a cheap new machine before a stopped one) were no better than what there was, and were dropped.
- A machine with a line of its own is joined by standing in that line. The one-minute allowance beside it, tried first, was of little use to anybody.
