"""`devcloud get`: a job's outputs, straight from the machine that keeps them, by the coordinator's leave."""

import http.client
import json
import os
import pathlib
import secrets
import shutil
import tarfile
import time
import urllib.parse

from .common import REFUSED, UNREACHABLE, ClientError, size, span
from .run import OVER, named_job, say

KEEPING_S = 300     # how long a machine may take to set an output aside


def get(link, args):
    job, path = named_job(args.what)
    if path is not None:
        return _fetch(link, job, path, _target(args.to, os.path.basename(path)), args)
    held = link.call("GET", f"/v1/jobs/{job}")
    paths = held.get("outputs") or []
    if not paths:
        later = "" if held["state"] in OVER else " yet"
        raise ClientError(REFUSED, f"job {job} kept no outputs{later}. Name a path of its checkout to have it kept while its "
                                   f"workspace is untouched: devcloud get {job}:<path>. Next time: devcloud run --out <path>")
    into = pathlib.Path(args.to or f"job-{job}")
    for path in paths:
        _fetch(link, job, path, into / path, args)
    return None


def _target(to, name):
    into = to is None or to.endswith("/") or os.path.isdir(to)
    return pathlib.Path(to or ".") / (name if into else "")


def _fetch(link, job, path, to, args):
    if os.path.lexists(to) and not args.force:
        raise ClientError(REFUSED, f"{to} is there already. Overwrite it with --force, or name another place with --to <path>")
    leave = _leave(link, job, path)
    to.parent.mkdir(parents=True, exist_ok=True)
    aside = to.with_name(f".{to.name}.{secrets.token_hex(4)}")
    began = time.monotonic()
    try:
        count = _download(leave, aside)
        if os.path.isdir(to) and not os.path.islink(to):
            shutil.rmtree(to)
        elif os.path.isdir(aside) and os.path.lexists(to):
            os.unlink(to)
        os.replace(aside, to)
    except (OSError, http.client.HTTPException, tarfile.TarError) as error:
        raise ClientError(UNREACHABLE, f"{path} did not arrive whole from its machine ({type(error).__name__}: {error}). "
                                       "Nothing was written; run the same command again") from None
    finally:
        if os.path.lexists(aside):
            shutil.rmtree(aside) if os.path.isdir(aside) else os.unlink(aside)
    if args.json:
        print(json.dumps({"job": job, "path": path, "to": str(to), "bytes": count}))
    else:
        print(f"{to}  ({size(count)} in {span(time.monotonic() - began)})")


def _leave(link, job, path):
    """The coordinator's leave to read one output, waited for while its machine sets the output aside."""
    until, told = time.monotonic() + KEEPING_S, False
    while True:
        leave = link.call("POST", f"/v1/jobs/{job}/ticket", {"path": path})
        if "url" in leave:
            return leave
        if not told:
            told = True
            say(f"job {job}'s machine is asked to keep {path}")
        if time.monotonic() > until:
            raise ClientError(UNREACHABLE, f"job {job}'s machine has not kept {path} within {span(KEEPING_S)}. Look at it with: "
                                           "devcloud machines; then run the same command again")
        time.sleep(1)


def _download(leave, to):
    """Writes the output to `to` and returns how many bytes came: a file with its mode, a directory from a tar stream."""
    parts = urllib.parse.urlsplit(leave["url"])
    connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=60)
    try:
        connection.request("GET", parts.path + (f"?{parts.query}" if parts.query else ""),
                           headers={"X-Ticket": leave["ticket"]})
        answer = connection.getresponse()
        if answer.status != 200:
            try:
                said = json.loads(answer.read()).get("error")
            except (ValueError, AttributeError):
                said = None
            raise ClientError(REFUSED, f"{said or f'its machine answered {answer.status}'}. To have it kept from the start: "
                                       "devcloud run --out <path>")
        counted = _Counted(answer)
        mode = answer.headers.get("X-Mode")
        if mode:
            with open(to, "wb") as f:
                shutil.copyfileobj(counted, f, 1 << 20)
            os.chmod(to, int(mode, 8) & 0o777)
        else:
            os.mkdir(to)
            with tarfile.open(fileobj=counted, mode="r|") as tar:
                tar.extractall(to, filter="data")
            shutil.copyfileobj(counted, open(os.devnull, "wb"))
        if answer.length:       # what Content-Length named and did not come
            raise http.client.IncompleteRead(b"", answer.length)
        return counted.count
    finally:
        connection.close()


class _Counted:
    def __init__(self, source):
        self.source, self.count = source, 0

    def read(self, count=-1):
        data = self.source.read(count)
        self.count += len(data)
        return data
