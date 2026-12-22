"""The scratch uplink's bootstrap for production peer executors."""
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "skills/sminos/scripts")]
import peer_guard
import sminos
import sminos_peer


def main():
    root = Path(os.environ["RW2_ROOT"])
    # clean_exec_env prepends Python's bin dir. Only the synthetic engine
    # may handle a fixture launch, even when that dir has another claude.
    bindir = root / "bin"
    if (bindir / "claude").resolve(strict=True) != HERE.parent / "wake_engine.py":
        raise ValueError("not-the-fixture-engine")
    os.environ["PATH"] = str(bindir) + os.pathsep + os.environ["PATH"]
    launch = sminos.run_claude_bg

    def guarded(args, cwd, settings):
        pin = peer_guard.target(root)
        if Path(cwd) != root / "work" or Path(cwd).resolve() != Path(cwd):
            raise ValueError("wrong-target-checkout")
        project = sminos.resolve_project(cwd, fresh=True)
        if not (project and project.id == pin["project"] and not sminos.guessed(project)
                and not sminos.not_carried(project, pin["identity"]["org"])):
            raise ValueError("wrong-target-project")
        # Keep a synthetic seat alive across admission, the 60s sender
        # window and a late executor audit. This is wake_engine's own
        # normal backstop; explicit teardown still owns the job.
        os.environ["WAKE_ENGINE_MAX_LIFE"] = "900"
        return launch(args, cwd, settings)

    sminos.run_claude_bg = guarded
    return sminos_peer.main()


if __name__ == "__main__":
    raise SystemExit(main())
