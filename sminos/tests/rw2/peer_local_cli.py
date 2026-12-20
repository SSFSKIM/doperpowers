"""Count the caller/daemon frames without retaining the call or credentials."""
import os
from pathlib import Path
import runpy
import socket
import sys

SCRIPTS = Path(__file__).resolve().parents[2] / "skills/sminos/scripts"


class Meter(socket.socket):
    measured = False
    total = 0

    def connect(self, address):
        super().connect(address)
        self.measured = address == os.path.join(os.environ["SMINOS_HOME"], "daemon", "cli.sock")

    def sendmsg(self, *args):
        sent = super().sendmsg(*args)
        if self.measured:
            Meter.total += sent
        return sent

    def sendall(self, data, *args):
        super().sendall(data, *args)
        if self.measured:
            Meter.total += len(data)

    def recv(self, *args):
        data = super().recv(*args)
        if self.measured:
            Meter.total += len(data)
        return data


if __name__ == "__main__":
    where = Path(os.environ["WAKE_ENGINE_STATE"]) / "wire"
    socket.socket = Meter
    try:
        runpy.run_path(str(SCRIPTS / "sminos_cli.py"), run_name="__main__")
    finally:
        with where.open("a") as f:
            print(Meter.total, file=f)
