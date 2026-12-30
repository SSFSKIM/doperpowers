---
name: pool
description: "Running a build, test suite, render, benchmark or GPU program on another machine with `devcloud run`: one queue in front of a pool of build and GPU machines. Use for any command that would load the machine this session runs on for more than a few seconds or needs Linux or an NVIDIA card, to see why a job waits, and to work on a pool machine by hand. Not for hosting a Claude Code thread on a cloud VM."
---

# The pool

`devcloud run -- '<command>'` sends the worktree as it is now, uncommitted
files included, to the machine where the job finishes soonest, streams its
output and exits with its status. You say what the job needs, never where.

    devcloud run --cores 8 --gb 16 -- 'cmake --build --preset release && ctest --preset release'
    devcloud run --gpu --after 412:build/bin -- build/bin/suite     # the bytes job 412 built, on a GPU machine
    devcloud top                                                     # what runs, what waits, why, until about when

`devcloud run --help` has every flag. If it says no pool is set up on this
machine, there is none for you to use; run the work as you did before.

- **From the id on, the job doesn't need your machine or your session.** A dropped
  connection or a stopped command leaves it running; `devcloud logs -f <id>`
  comes back to it with its exit status. For a long job use `--detach`, then
  wait on `logs -f` in the background. Don't poll: one held connection does it.
- **Later edits don't reach a job already submitted**, and a build and the
  tests of it are two jobs that may run in different checkouts. Put them in
  one command, or name the build with `--after <id>:<path>`. `--in <id>` goes
  on in that job's checkout as it left it, without your newer edits.
- **The first job of a repository sends its whole history**, later ones only
  what changed. Of a very large repository send what the job needs:
  `--only <dir>`, as often as needed; the job then has no git history.
- **A checkout is used again when it is free**, so a build tree of an earlier
  job of your project may lie there, as it would in your worktree; the end of the run
  says so. Where that must not be, begin the command with
  `git clean -xffdq &&`.
- **A job may go to any machine, also one made a minute ago.** Only the
  checkout, named outputs and what the repository's `devenv/pool.toml` prepares
  are there; a file you once put into some machine's home directory isn't. Bring
  such data as an output (`--out`, then `--after <id>:<path>`) or from where it
  is published. `--on <machine>` works too, at the price of waiting for that one.
- **State true figures, and call the same work by the same `--name`.** Memory
  is a limit: a job over it is ended. What is kept for a job, and whether a
  machine is made for it, goes by what earlier runs of its name used; a new
  name with a high claim waits longer. One that outgrows that on a full machine
  runs again with all it asked for (`--once` keeps it all from the start). The
  end of each run says what it used; without figures it takes those.
- **Machines come when work waits** and go when they are idle, so a wait that
  says a machine is starting needs nothing from you. If a machine is taken away
  under a job, the job runs again by itself; `--once` is for one that must not.
- **Looking again and again** (change a line, render, look): say `--limit 5m` or
  less and ask for 4 cores, 12 GB and 7 GB of a card at most. Such a job goes
  before the others, beside what runs, one of a session at a time; at its limit
  it is ended.
- **Work nobody waits for by the hour** (a sweep, a long series of renders):
  `--background`. It gives its processors to whoever wants them and takes room
  beside other jobs. After two hours without any it gets a machine made, one for
  all such work. Send it as jobs of
  under an hour each: one whose machine is taken away begins again from nothing.
- **Waiting is explained** by `devcloud top` and `ps`. A session can't move
  another aside, and asking one to isn't needed: for a real deadline,
  `devcloud first 2h --why "<what>"` puts your project's jobs ahead for that
  time, one window per project, visible to everyone. Where a few jobs hold up
  many others' work (a landing's last builds), put those first by number:
  `devcloud first <job>… --why "<what>"`, in that order, with what they wait for.
- **Build for a GPU job in a job of its own.** The processors beside a card are
  few, and a build there keeps the card idle and everybody's GPU jobs waiting.
  Build without `--gpu`, bring the result with `--after <id>:<path>` (once for each
  file the job reads, not a whole build directory: it may come from another
  continent, at a price by the gigabyte), and ask only for the cores and memory
  the GPU program itself takes. Give it a `--limit`: some machines with a card take
  only jobs that say they end soon.
- **A job that needs a Mac** says `--os macos` and a `--limit`. `--gpu` is Metal there, and the
  card's memory is the machine's own: count it in `--gb`. A Mac that others use by
  hand too keeps its own line: the job stands in it with its `--limit`, `--cores` and
  `--gb`, which it needs true and small, and `devcloud top` says what is ahead of it.
  Send a build and the test that goes on in its checkout (`--in <id>`) together: the
  second is placed by when it was sent, so it doesn't wait twice.
- **A fault or a hang on an NVIDIA card** ends the job whose program caused it, and its
  last line says so. The others on the card go on, so a program that has not run
  clean before needs no card to itself.
- **The disk is shared too.** When one is all but full, the job with the most files there
  ends: for good where it holds more than 25 GB, else to run again. Two whole builds and
  their archives in one checkout come to that.
- What a job leaves outside its outputs may be gone: name what you need with
  `--out <path>` and fetch it with `devcloud get <id>`. Outputs stay three days,
  those over 64 MB until their machine needs the room: mostly half a day, at least
  three hours. Every GB that another machine reads of them is on the bill, about
  as much as an hour of eight processors, so the next job goes where they lie
  unless that ends much later.

**Timings** compare only on a machine with nothing beside them: `--alone --on
<machine or kind>` for one command, or `devcloud hold <machine>`, which returns
once the machine is yours, for a series you run over `devcloud ssh`. It ends by
itself when unused; `devcloud cancel <id>` gives it back at once. Everybody
else's jobs wait meanwhile, so keep it to what is timed: builds, pictures that
are only compared, and unpacking go in a job before it, without `--alone`
(over half the time machines were kept so, their card stood idle).

By hand: `devcloud machines` lists the machines you may use (and, below them, the hosts agents live on, which take no jobs) and
`devcloud ssh <name>` opens one from any of the hosts, for looking and small
things; `rsync -e "devcloud ssh" … <name>:<path>` copies. Heavy work by
hand takes room the queue can't see, so send it through `run`. A machine that
is off is started with `devcloud up <name>`; it stays up while you are connected.
`devcloud report` says what the machines cost and what was wasted.
