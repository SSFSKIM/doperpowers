"""What the launchers run (`sminos`, bin/sminos): sminos.py imported as the module `sminos`, then its main.

Python compiles the script it is given on every run and caches only what it imports; sminos.py is long enough that
compiling it was half of a short verb's CPU, and the mods, the hooks and every session's calls run short verbs all
the time. Imported, it is read from its cached bytecode. The module is then `sminos` itself rather than `__main__`
(sibling_module binds either). The daemon's service and its children still run sminos.py.

Its own directory is put on the path first: Python adds a script's directory only where safe-path mode is off, and a
runner such as runpy.run_path adds none.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))

import sminos  # noqa: E402

sminos.main()
