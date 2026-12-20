"""Seed a real MAWS replay session's missing hook record (no imitation endpoint frames).

Called only with the producer's closed environment, from its own project.
RW1 verifies the running engine <-> app pair before passing the identities here.
"""
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/sminos/scripts"))
import sminos
import sminos_records as records


def register(engine, app):
    cwd = os.getcwd()
    project = sminos.resolve_project(cwd)
    sminos.record_config_dir(engine)
    peer, = (peer for peer in sminos.peer_records() if peer.get("sessionId") == engine
             and peer.get("cwd") == cwd and peer.get("name") == app and sminos.peer_running(peer))
    records.establish(engine, records.hook_provenance(marked=True))
    records.set_controller(engine, "B")
    sminos.join_on_sight(project, engine, None, peer, True, marked=True, own=True)


if __name__ == "__main__":
    register(*sys.argv[1:])
