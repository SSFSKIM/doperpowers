"""Ownership of RW2's Unix launchers, distinct from detached engine jobs."""
from contextlib import contextmanager
import os
import signal
import subprocess


def install_shutdown():
    """Interrupt an in-progress controller request, unwinding through its finally blocks."""
    def shutdown(signum, frame):
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, shutdown)


def _kill_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass  # Already exited.


def run(args, *, timeout, input=None, capture_output=False, check=False, **kwargs):
    """Like subprocess.run for fixture calls, owning the entire launch group.

    A blocked engine launch belongs to the worker's group, not the engine's
    detached-helper registry. End it before control returns to the job sweep.
    """
    if input is not None:
        kwargs["stdin"] = subprocess.PIPE
    if capture_output:
        kwargs["stdout"] = kwargs["stderr"] = subprocess.PIPE
    with subprocess.Popen(args, start_new_session=True, **kwargs) as proc:
        try:
            out, err = proc.communicate(input, timeout=timeout)
        except BaseException:
            _kill_group(proc)
            raise  # Popen.__exit__ reaps the leader and closes the pipes.
    result = subprocess.CompletedProcess(args, proc.returncode, out, err)
    if check:
        result.check_returncode()
    return result


def stop(proc, timeout=5, group=False):
    """Ask the owner to unwind; escalate only on a failed wait. group requires a new session."""
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout)
    except BaseException as exc:
        if group:
            _kill_group(proc)
        else:
            proc.kill()
        proc.wait()
        if not isinstance(exc, subprocess.TimeoutExpired):
            raise


@contextmanager
def rollback(close):
    try:
        yield
    except BaseException:
        close()
        raise


def cleanup(*callbacks):
    """Try every independent release before reporting the first error."""
    first = None
    for close in callbacks:
        try:
            close()
        except BaseException as exc:
            if first is None:
                first = exc
    if first is not None:
        raise first
