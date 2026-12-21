"""The thread's checklist (D1 and D2 of
docs/doperpowers/specs/2026-12-21-thread-checklist-design.md): `task mine
<verb> ...` runs `sminos mine <verb> ...`, which keeps the list for the
caller's thread. Like the human's board (`human.py`), it is recognized before
anything of the ticket board, so it works in any directory with no board
configured, and never calls GitHub.

`main.py` hands `mine` forms here before it imports the ticket board's
modules: the whole call is to stay under 0.3 s, and this module imports only
`sminos_client`, `common` and `human.asks_help`. Every argument after `mine`
is forwarded as given; sminos validates the verb and its flags.

The run: sminos found as every call `task` makes to it is
(`sminos_client.find`), bounded at `sminos_client.TIMEOUT`. Standard input,
output and error are this process's own, handed over unread. The exit is kept
when it is 0, 2 or 3; anything else (sminos's 1, 4, 75, a signal) is 1.

The help: `HELP` (`mine_help.txt`) is the feature's only standing text. A
`-h` or `--help` before any `--` prints it whole and runs nothing, sminos or
not; a bare `task mine` prints it and exits 2.
"""
import pathlib
import subprocess
import sys

import sminos_client
from common import FAILED, USAGE
from human import asks_help

KEPT_EXITS = (0, 2, 3)
HELP = (pathlib.Path(__file__).resolve().parent / "mine_help.txt").read_text()


def run(args):
    """Run `sminos mine` with `args` (everything after `task mine`); the exit `task` ends with."""
    if not args:
        sys.stdout.write(HELP)
        return USAGE
    if asks_help(args):
        sys.stdout.write(HELP)
        return 0
    cli = sminos_client.find()
    if not cli:
        sys.stderr.write("task mine: the checklist is kept by sminos, which is not installed here (looked for: "
                         "TASK_SMINOS, else sminos on the PATH, else the doperpowers marketplace's clone)\n")
        return FAILED
    try:
        done = subprocess.run([cli, "mine"] + args, timeout=sminos_client.TIMEOUT)
    except subprocess.TimeoutExpired:
        sys.stderr.write("task mine: sminos mine %s gave no answer within %d s\n" % (args[0], sminos_client.TIMEOUT))
        return FAILED
    except OSError as e:
        sys.stderr.write("task mine: sminos (%s) could not be run: %s\n" % (cli, e.strerror or e))
        return FAILED
    return done.returncode if done.returncode in KEPT_EXITS else FAILED
