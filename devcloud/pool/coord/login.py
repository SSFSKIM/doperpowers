"""Who may log in on a machine by hand: whoever may submit jobs, which run there as the same user anyway.

The coordinator signs a key that the asking host made for itself, for one machine and an hour, and every runner lets in what the
coordinator signed. So no host holds a key of another's or the person's, and a host whose token is taken away gets no further."""

import pathlib
import subprocess
import sys
import tempfile
import urllib.parse

from .store import fail

FOR = "-5m:+1h"     # a login begins within it and may last longer; the clocks of two machines may differ a little


class Logins:
    def __init__(self, store):
        self.store, self.key = store, store.path / "login_ca"
        if not self.key.exists():           # one of its own for each record's directory: the runners are told the new one as they ask
            aside = store.path / "login_ca.new"
            for path in (aside, aside.with_suffix(".new.pub")):
                path.unlink(missing_ok=True)
            try:
                self.keygen("-t", "ed25519", "-N", "", "-C", "devcloud-pool", "-f", aside)
                aside.with_suffix(".new.pub").replace(self.key.with_suffix(".pub"))
                aside.replace(self.key)
            except (OSError, subprocess.SubprocessError) as error:
                print(f"no logins for the hosts: {getattr(error, 'stderr', '') or error}", file=sys.stderr, flush=True)
                return
        self.store.login_ca = " ".join(self.key.with_suffix(".pub").read_text().split()[:2])

    @staticmethod
    def keygen(*words):
        subprocess.run(["ssh-keygen", "-q", *map(str, words)], check=True, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20)

    def sign(self, machine, who, key):
        """What `who` needs to log in on `machine` with its own public `key`."""
        facts = self.store.facts(machine)
        if not self.store.login_ca or not facts.get("login") or not facts.get("serve"):
            fail(409, "no-login", f"{machine} doesn't let the pool's logins in.")
        kind, blob = key.split()[:2]        # what else the line holds is the host's own business
        if kind != "ssh-ed25519" or not blob.isascii():
            raise ValueError("expected an ed25519 public key")
        with tempfile.TemporaryDirectory() as at:
            at = pathlib.Path(at) / "key.pub"
            at.write_text(f"{kind} {blob}\n")
            try:
                self.keygen("-s", self.key, "-I", f"devcloud {who}", "-n", machine, "-V", FOR, at)
            except subprocess.CalledProcessError:
                raise ValueError("ssh-keygen doesn't take this key") from None
            certificate = at.with_name("key-cert.pub").read_text()
        return dict(facts["login"], certificate=certificate, address=urllib.parse.urlsplit(facts["serve"]).hostname)
