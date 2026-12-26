"""`python3 -m pool.runner --config <file>` runs; `python3 -m pool.runner install [--config <file>]` makes it a service.
The config is `config.json` beside the directory the package was copied to, unless named; everything the runner has lies
beside it."""

import argparse
import os
import signal
import sys

from . import launch
from .install import install, uninstall
from .loop import Runner


def main():
    p = argparse.ArgumentParser(prog="python3 -m pool.runner", description=__doc__.split("\n")[0])
    p.add_argument("what", nargs="?", choices=["run", "install", "uninstall"], default="run")
    p.add_argument("--config", default=str(launch.APP.parent / "config.json"))
    a = p.parse_args()
    if not os.path.exists(a.config):
        sys.exit(f"no config at {a.config}")
    if a.what != "run":
        status, said = (install if a.what == "install" else uninstall)(a.config)
        print(said)
        return status
    os.umask(0o022)
    signal.signal(signal.SIGTERM, lambda *_: os._exit(0))      # the store has everything
    Runner(a.config).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
