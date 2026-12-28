"""The pool's commands (`devcloud run`, `ps`, …): their arguments and their endings."""

import os
import sys

from .common import LEFT, NO_STATUS, REFUSED, UNREACHABLE, ClientError, Left, project_of

VERBS = ("run", "ps", "logs", "get", "cancel", "top", "machines", "ssh", "hold", "first", "add", "remove", "up", "down", "report", "pool")
EXITS = f"""Exit: the job's own status, and of the tool's own
  {REFUSED}  refused: nothing was submitted or changed
  {UNREACHABLE}  the coordinator did not answer
  {NO_STATUS}  the job ended without a status of its command: cancelled, lost, or over its memory or time
  {LEFT}  stopped watching (Ctrl-C, SIGTERM); the job goes on"""
RUN = """The job gets this worktree as it is now: tracked and untracked files, not ignored ones. Later edits don't
reach it, and it goes on when this machine sleeps. Its output comes to stdout, what the tool says to stderr.

  devcloud run --cores 8 --gb 16 -- 'cmake --build --preset release && ctest --preset release'
  devcloud run --cores 16 --out build/bin --detach -- 'make -j16'        # prints 412
  devcloud run --gpu --after 412:build/bin -- build/bin/render scene     # those very files, on any machine
  devcloud run --in 412 -- 'ctest --rerun-failed'                        # in 412's tree, on its machine

Without --cores, --gb or --gpu-gb a job gets what the same --name or command used before.
"""


def figure(text):
    value = float(text)
    return int(value) if value == int(value) else value


def parser():
    import argparse

    class Parser(argparse.ArgumentParser):
        def error(self, message):
            raise ClientError(REFUSED, f"{message}. See: {self.prog} --help")

    top = Parser(prog="devcloud", description="Jobs on the pool's machines.", epilog=EXITS,
                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = top.add_subparsers(dest="verb", required=True, parser_class=Parser)

    def verb(name, about, **more):
        return sub.add_parser(name, help=about, description=about, **more)

    def shows(p):
        p.add_argument("--json", action="store_true", help="the coordinator's answer as one line of JSON")

    p = verb("run", "run a command on the machine where it ends soonest", usage="devcloud run [options] -- <command>",
             epilog=f"{RUN}\n{EXITS}", formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--cores", type=figure, metavar="N")
    p.add_argument("--gb", type=figure, metavar="N", help="memory it may take; more ends it")
    p.add_argument("--gpu", action="store_true")
    p.add_argument("--gpu-gb", type=figure, metavar="N")
    p.add_argument("--alone", action="store_true", help="nothing else on its machine, for timings")
    p.add_argument("--risky", action="store_true", help="the same as --gpu now: a fault of a GPU ends the job that caused it and no other")
    p.add_argument("--on", metavar="MACHINE|KIND")
    p.add_argument("--os", choices=("linux", "macos"), default="linux")
    p.add_argument("--after", action="append", default=[], metavar="JOB[:PATH]",
                   help="once that job succeeded, with that output of it at the same path")
    p.add_argument("--in", dest="within", type=int, metavar="JOB",
                   help="in the tree that job left, as it left it; this worktree is not sent")
    p.add_argument("--limit", metavar="DURATION", help="the longest it may run: 20m, 2h; a small job of 5m at most goes before others")
    p.add_argument("--out", action="append", default=[], metavar="PATH",
                   help="keep this file or directory, ignored by git or not, named from the checkout's root")
    p.add_argument("--only", action="append", default=[], metavar="PATH",
                   help="send this directory or file alone, and devenv/: for a large repository; the job has no git history then")
    p.add_argument("--name", metavar="TEXT", help="what the same work is called next time")
    p.add_argument("--background", action="store_true", help="give way to what someone waits for")
    p.add_argument("--detach", action="store_true", help="print the job's number and return")
    p.add_argument("--once", action="store_true", help="never run it a second time by itself")
    p.add_argument("--env", action="append", default=[], metavar="NAME[=VALUE]")
    p.add_argument("--project", metavar="OWNER/REPO", help="where origin doesn't say it")
    p.add_argument("--key", metavar="HEX", help="ask again for a submission that got no answer")
    shows(p)

    p = verb("ps", "this project's jobs, or one job and why it waits")
    p.add_argument("job", nargs="*", type=int)
    p.add_argument("--all", action="store_true", help="every project's")
    p.add_argument("--project", metavar="OWNER/REPO")
    p.add_argument("--state", choices=("queued", "granted", "running", "unknown", "finished", "cancelled", "lost"),
                   help="unknown: on a machine that is not heard from")
    p.add_argument("--limit", type=int, default=20)
    shows(p)
    p = verb("logs", "a job's output so far, or with -f to its end")
    p.add_argument("job", type=int)
    p.add_argument("-f", "--follow", action="store_true", help="stay to the end and exit with the job's status")
    p.add_argument("--from", dest="start", type=int, default=0, metavar="BYTE")
    p.add_argument("--tail", type=int, metavar="LINES")
    p = verb("get", "a file or directory a job made", usage="devcloud get <job>[:<path>] [--to PATH] [--force]")
    p.add_argument("what", metavar="job[:path]")
    p.add_argument("--to", metavar="PATH", help="a file, or a directory (one that is there, or with / at its end) to put it in; else its own name here, "
                        "or job-<n>/ for all of a job's outputs")
    p.add_argument("--force", action="store_true", help="overwrite what is there")
    shows(p)
    p = verb("cancel", "end jobs, or take them out of the queue")
    p.add_argument("job", nargs="+", type=int)
    shows(p)
    p = verb("top", "every machine with its load and jobs, and what waits for what")
    shows(p)
    p = verb("machines", "the machines, or a change to one")
    p.add_argument("name", nargs="?")
    p.add_argument("--state", choices=("open", "draining", "out", "gone"),
                   help="draining: finish what runs, take nothing new; gone: it is not there any more")
    p.add_argument("--projects", metavar="OWNER/REPO,…|all")
    p.add_argument("--may", metavar="start,stop,delete|nothing", help="what the pool may do with the machine itself")
    shows(p)
    p = verb("ssh", "a shell or a command on a machine by hand", usage="devcloud ssh <machine> [-- <command>]")
    p.add_argument("machine")
    p = verb("hold", "a machine to yourself, to measure on it by hand over ssh; returns once you have it",
             epilog="It waits its turn like a job that runs --alone, which is the better way for a timing that is one command. It ends by "
                    "itself when nobody is connected and nothing runs there for a while.")
    p.add_argument("machine", metavar="MACHINE|KIND")
    p.add_argument("--for", dest="most", default="2h", metavar="DURATION", help="at most, once you have it (2h)")
    p.add_argument("--idle", default="15m", metavar="DURATION", help="let go after that long unused (15m)")
    p.add_argument("--project", metavar="OWNER/REPO", help="where origin doesn't say it")
    p = verb("first", "put single jobs, or this project's for a while, before the others",
             usage="devcloud first <job>… | <duration> --why <text>",
             epilog="Jobs go in the order given, each after what it still waits for (--after, --in), until they have ended. Everybody sees who did "
                    "it and why.")
    p.add_argument("what", nargs="+", metavar="JOB|DURATION")
    p.add_argument("--why", required=True)
    p.add_argument("--project", metavar="OWNER/REPO")
    shows(p)
    p = verb("add", "put the runner on a Linux machine, or bring it up to date")
    p.add_argument("target", metavar="ssh-target")
    p.add_argument("--name", required=True)
    p.add_argument("--projects", metavar="OWNER/REPO,…|all", help="whose jobs may go there; needed the first time")
    p.add_argument("--may", metavar="start,stop,delete|nothing")
    p.add_argument("--kind", metavar="TEXT", help="what `run --on` can call machines like this one")
    p.add_argument("--cloud", metavar="ACCOUNT:PLACE/NAME", help="where the pool can switch it, as --may allows")
    p.add_argument("--owner", metavar="TEXT")
    p.add_argument("--renew", action="store_true", help="give it a new token")
    p.add_argument("--replace", action="store_true", help="put it in the place of the machine of that name, which is gone for good")
    p.add_argument("--wait", type=int, default=60, help="seconds to wait for its first report")
    p = verb("remove", "take a machine out of the pool and everything of the pool off it")
    p.add_argument("machine")
    p.add_argument("--wait", metavar="DURATION", help="for what runs there, or needs its outputs, to end")
    p = verb("up", "switch a machine on, or make one more of a kind, before work asks for it")
    p.add_argument("machine", nargs="?")
    p.add_argument("--kind", metavar="KIND")
    p.add_argument("--wait", metavar="DURATION", help="until it is up")
    shows(p)
    p = verb("down", "switch a machine off that nothing uses, without waiting until it has been idle for long")
    p.add_argument("machine")
    p.add_argument("--delete", action="store_true", help="for good, with its disk; outputs of its jobs are kept elsewhere first")
    p.add_argument("--force", action="store_true", help="delete one that is off with what only its disk holds")
    p = verb("report", "what the machines cost, for whom, and what was wasted",
             epilog="Costs are what the clouds charge for the machines, before tax, by their list prices. Traffic and the coordinator's own "
                    "machine are not in them.")
    p.add_argument("--since", default="7d", metavar="7d|DATE", help="a duration, or a date like 2027-01-31")
    p.add_argument("--project", metavar="OWNER/REPO", help="this project's part alone")
    p.add_argument("--brief", action="store_true", help="a few lines: the cost, how much was used, why each machine was made")
    shows(p)
    p = verb("pool", "set up the coordinator and this Mac to use it, say which machines it may make, copy its record here, look for "
                     "machines the record doesn't know, or say how a project's jobs run",
             usage="devcloud pool coordinator <ssh-target> [--listen ADDRESS:PORT] [--cache GB] | devcloud pool profile [--file FILE]"
                   " | devcloud pool backup|sweep [--install] | devcloud pool project <owner/repo> --toml FILE|none")
    p.add_argument("action", choices=("coordinator", "profile", "backup", "sweep", "project"))
    p.add_argument("target", metavar="ssh-target|owner/repo", nargs="?")
    p.add_argument("--toml", metavar="FILE|none", help="project: what stands in for devenv/pool.toml in checkouts without one")
    p.add_argument("--install", action="store_true", help="from now on by itself, on a Mac that is always on: backup every minute, sweep every ten")
    p.add_argument("--file", help="profile, sweep: another file than pool.toml in the private profile")
    p.add_argument("--listen", metavar="ADDRESS:PORT", help="else its tailnet address, port 8733")
    p.add_argument("--cache", metavar="GB", type=float, help="coordinator: how much of its disk is for what jobs compiled, shared by all machines on the next "
                                                             "port; 0 ends it, and without this it stays as it is")
    return top


def here(given):
    """The project of the worktree the command runs in, or None."""
    if given:
        return given
    import subprocess
    from .repository import environment
    done = subprocess.run(["git", "config", "--get", "remote.origin.url"], capture_output=True, text=True, env=environment())
    return project_of(done.stdout)


def dispatch(argv):
    # What follows -- is the command's, whatever it looks like.
    cut = argv.index("--") if "--" in argv else len(argv)
    if argv[:1] == ["ssh"] and len(argv) > 2 and argv[2] != "--" and not argv[1].startswith("-"):
        argv, cut = [*argv[:2], "--", *argv[2:]], 2         # as ssh takes it, for what calls it in ssh's place: rsync -e "devcloud ssh"
    argv, command = argv[:cut], argv[cut + 1:]
    args = parser().parse_args(argv)
    if command and args.verb not in ("run", "ssh"):
        raise ClientError(REFUSED, f"devcloud {args.verb} takes no command after --")
    if args.verb == "run":
        from .run import run
        return run(args, command)
    if args.verb == "hold":
        from .hold import hold
        return hold(args)
    if args.verb == "pool" and args.action == "coordinator":
        from .install import coordinator
        if not args.target:
            raise ClientError(REFUSED, "say on which machine: devcloud pool coordinator <ssh target>")
        return coordinator(args)
    from .common import settings
    from .link import Link
    with Link(*settings()) as link:
        return serve(link, args, command)


def serve(link, args, command):
    if args.verb == "pool" and args.action == "project":
        import pathlib
        import tomllib
        if not args.target or args.target.count("/") != 1 or not args.toml:
            raise ClientError(REFUSED, "say which and what: devcloud pool project <owner/repo> --toml <file>")
        try:
            text = None if args.toml == "none" else pathlib.Path(args.toml).read_text()
            tomllib.loads(text or "")
        except (OSError, ValueError) as error:
            raise ClientError(REFUSED, f"{args.toml}: {error}") from None
        link.call("POST", "/v1/projects", {"project": args.target, "pool_toml": text})
        print(f"{args.target}: checkouts without devenv/pool.toml " + ("get nothing in its place" if text is None else "get this one"))
        return None
    if args.verb in ("up", "down") or args.verb == "pool" and args.action == "profile":
        from . import machines
        return {"up": machines.up, "down": machines.down, "pool": machines.profile}[args.verb](link, args)
    if args.verb == "pool":
        from .backup import backup, install
        from .machines import sweep
        done = {"backup": backup, "sweep": sweep}[args.action](*([link] if args.action == "backup" else [link, args]))
        return install(args.action, args.file) if args.install else done
    if args.verb == "add":
        from .install import add
        return add(link, args)
    if args.verb == "remove":
        from .install import remove
        return remove(link, args)
    if args.verb == "ssh":
        from .login import shell
        return shell(link, args.machine, command)
    if args.verb == "get":
        from .outputs import get
        return get(link, args)
    if args.verb == "report":
        from .report import report
        return report(link, args)
    from . import show
    if args.verb == "ps":
        return show.jobs(link, args, None if args.all or args.job else here(args.project))
    if args.verb == "first":
        if all(word.isdecimal() for word in args.what):
            return show.first_jobs(link, args)
        if len(args.what) > 1:
            raise ClientError(REFUSED, "give the jobs' numbers, or one duration")
        project = here(args.project)
        if not project:
            raise ClientError(REFUSED, "no project here to put first. Name it: --project owner/repo")
        return show.first(link, args, project)
    if args.verb == "logs" and args.follow:
        from .run import interruptible
        interruptible()
    return {"logs": show.logs, "cancel": show.cancel, "top": show.top, "machines": show.machines}[args.verb](link, args)


def main(argv):
    verb = f"devcloud {argv[0]}" if argv else "devcloud"
    try:
        code = dispatch(argv) or 0
        sys.stdout.flush()
        return code
    except ClientError as error:
        print(f"{verb}: {error}", file=sys.stderr)
        return error.code
    except Left:
        return LEFT
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
        return 0
