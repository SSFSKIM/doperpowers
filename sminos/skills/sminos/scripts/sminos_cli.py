"""What the launchers run (`sminos`, bin/sminos): sminos.py imported as the module `sminos`, then its main.

Python compiles the script it is given on every run and caches only what it imports; sminos.py is long enough that
compiling it was half of a short verb's CPU, and the mods, the hooks and every session's calls run short verbs all
the time. Imported, it is read from its cached bytecode. The module is then `sminos` itself rather than `__main__`
(sibling_module binds either). The daemon's service names sminos.py, whose `daemon run` executes this file
in its place (sminos.run_imported), as its uplink is started: a script's syntax tree stays in memory while it runs.
Its short children still run sminos.py.

Its own directory is put on the path first: Python adds a script's directory only where safe-path mode is off, and a
runner such as runpy.run_path adds none.

The far end of a session's move (`move-cargo`) imports sminos_move_cargo alone and runs on any Python 3.9: a connection
of its own, started by the other machine.

A session's bridge child (`bridge`, one for every session, for its life) imports sminos_bridge alone: sminos.py is
megabytes a child rarely has a use for (sminos_light).

The common verbs go to `daemon run`'s executor first (sminos_thin, the events spec's M6): served there, sminos.py is
never imported here; anything short of the executor's acceptance runs today's path below, whole.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

import sminos_thin  # noqa: E402

if sminos_thin.wanted(sys.argv[1:]):
    sminos_thin.call(sys.argv[1:])   # returns only when today's path is to run the verb

if sys.argv[1:2] == ["move-cargo"]:
    import sminos_move_cargo
    sys.exit(sminos_move_cargo.main(sys.argv[2:]))

if sys.argv[1:2] == ["bridge"] and sys.version_info >= (3, 10):   # sminos.MIN_PYTHON: older, sminos.py says so
    import sminos_bridge
    sminos_bridge.main(sys.argv[2:])   # returns only when its arguments are not the mod's, for the parser to say

import sminos  # noqa: E402

sminos.main()
