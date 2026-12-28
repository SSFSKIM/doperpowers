"""Setting machines up over ssh (pool/client/install.py, remote.py), against an ssh that runs the command in a home of
its own and a package whose programs only say what they were told."""

import contextlib
import io
import json
import os
import pathlib
import stat
import sys
import time
from unittest import mock

import _path  # noqa: F401
from pool_standin import TOKEN, ClientBase
from pool.client import install, login
from pool.client.common import UNREACHABLE, ClientError

SSH = """#!/bin/sh
printf '%s\\n' "$*" >> "$REMOTE/argv"
while [ "$1" != -- ]; do shift; done
shift 2
[ -e "$REMOTE/down" ] && { echo "connect to host: timed out" >&2; exit 255; }
[ $# = 0 ] && { echo shell; exit 0; }
HOME="$REMOTE/home" exec sh -c "$*"
"""
TAILSCALE = "#!/bin/sh\necho 100.64.0.7\n"
RUNNER = """import json, pathlib, sys
base = pathlib.Path.cwd().parent
if (base / "refuse").exists():
    print("lingering can't be turned on; as root: loginctl enable-linger dev")
    sys.exit(1)
(base / "installed").write_text(json.dumps([sys.argv[1:], pathlib.Path("pool/wire.py").exists()]))
print("the runner runs")
"""
COORD = """import json, pathlib, sys
base = pathlib.Path.cwd().parent
with open(base / "calls", "a") as f:
    f.write(json.dumps(sys.argv[1:]) + "\\n")
if "admin" in sys.argv:
    print("client-token")
"""


class InstallTest(ClientBase):
    def setUp(self):
        super().setUp()
        self.remote = self.tmp / "remote"
        (self.remote / "home").mkdir(parents=True)
        programs = self.tmp / "bin"
        programs.mkdir()
        for name, text in (("ssh", SSH), ("tailscale", TAILSCALE)):
            (programs / name).write_text(text)
            (programs / name).chmod(0o755)
        (programs / "python3").symlink_to(sys.executable)
        package = self.tmp / "package"
        for path, text in (("__init__.py", ""), ("wire.py", "WIRE = 1\n"), ("runner/__init__.py", ""), ("runner/__main__.py", RUNNER),
                           ("coord/__init__.py", ""), ("coord/__main__.py", COORD), ("client/__init__.py", "")):
            (package / path).parent.mkdir(parents=True, exist_ok=True)
            (package / path).write_text(text)
        order = install.order

        def linux(*args, **kwargs):
            answer = order(*args, **kwargs)
            self.reports(args[1])
            return {**answer, "system": "Linux"} if "system" in answer else answer
        for patch in (mock.patch.dict(os.environ, {"PATH": f"{programs}:{os.environ['PATH']}", "REMOTE": str(self.remote)}),
                      mock.patch.object(install, "PACKAGE", package), mock.patch.object(install, "order", linux)):
            patch.start()
            self.addCleanup(patch.stop)
        self.base = self.remote / "home/.local/share/devcloud-pool"
        self.heard = True

    def reports(self, what):
        """The runner, once installed, is heard after a moment."""
        if what["do"] == "runner" and self.heard:
            import threading
            name = what["config"]["name"]
            threading.Timer(0.3, lambda: self.pool.machines[name].update(
                heard=time.time(), reachable=True, facts={"cores": 16, "gb": 62.7, "gpus": [{"name": "A1"}]})).start()

    def test_a_machine_added_and_updated(self):
        code, out, err = self.client("add", "dev@blue.example", "--name", "blue", "--projects", "a/b,c/d")
        self.assertEqual((code, out), (0, "blue takes jobs: 16 cores, 63 GB, A1\n"), err)
        config = self.base / "config.json"
        self.assertEqual(json.loads(config.read_text()), {"coordinator": self.pool.url, "name": "blue", "token": "runner-token"})
        self.assertEqual(stat.S_IMODE(config.stat().st_mode), 0o600)
        self.assertEqual(json.loads((self.base / "installed").read_text()), [["install"], True])
        self.assertFalse((self.base / "app/pool/coord").exists())
        entry = self.pool.machines["blue"]
        self.assertEqual((entry["ssh"], entry["projects"], entry["permissions"]),
                         ("dev@blue.example", ["a/b", "c/d"], {"start": False, "stop": False, "delete": False}))
        # The token was on no command line and in no output.
        for text in ((self.remote / "argv").read_text(), out, err):
            self.assertNotIn("runner-token", text)
        # Again: the same token, what the owner put into the config kept, the package new.
        config.write_text(json.dumps({**json.loads(config.read_text()), "token": "kept", "rule": "./may-run"}))
        code, out, err = self.client("add", "dev@blue.example", "--name", "blue")
        self.assertEqual((code, out), (0, "blue is up to date and takes jobs: 16 cores, 63 GB, A1\n"), err)
        held = json.loads(config.read_text())
        self.assertEqual((held["token"], held["rule"], entry["projects"], entry["renew"]), ("kept", "./may-run", ["a/b", "c/d"], False))
        self.assertEqual(sorted(p.name for p in self.base.iterdir()), ["app", "config.json", "installed"])
        # A new token where one is asked for, or the machine has lost its own; not while it is at work.
        code, _, err = self.client("add", "dev@blue.example", "--name", "blue", "--renew")
        self.assertEqual(code, 240)
        self.assertIn("devcloud machines <name> --state out", err)
        self.assertEqual(json.loads(config.read_text())["token"], "kept")
        self.pool.machines["blue"]["state"] = "out"
        code, out, err = self.client("add", "dev@blue.example", "--name", "blue", "--renew")
        self.assertEqual((code, out), (0, "blue is up to date and reports: 16 cores, 63 GB, A1\n"))
        self.assertIn("it is out and takes no job until: devcloud machines blue --state open", err)
        self.assertEqual(json.loads(config.read_text())["token"], "runner-token")
        config.write_text(json.dumps({"name": "blue", "coordinator": self.pool.url}))
        self.pool.machines["blue"].update(state="open", heard=time.time() - 60)
        self.assertEqual(self.client("add", "dev@blue.example", "--name", "blue")[0], 0)
        self.assertEqual(json.loads(config.read_text())["token"], "runner-token")

    def test_a_machine_given_back(self):
        self.client("add", "dev@blue.example", "--name", "blue", "--projects", "a/b")
        blue, config = self.pool.machines["blue"], self.base / "config.json"
        self.pool.jobs.update({5: {"id": 5, "state": "finished", "machine": "blue"}, 7: {"id": 7, "state": "running", "machine": "blue"},
                               8: {"id": 8, "state": "queued", "machine": None, "after": [{"job": 5, "path": "a"}]},
                               9: {"id": 9, "state": "queued", "machine": None, "after": [{"job": 7, "path": None}]}})
        self.pool.jobs[10] = {"id": 10, "state": "queued", "machine": None, "in": 5}
        code, _, err = self.client("remove", "blue")
        self.assertEqual((code, blue.get("state", "open")), (240, "open"))
        self.assertIn("is needed for job 10, which can go on nowhere else", err)
        del self.pool.jobs[10]
        code, _, err = self.client("remove", "blue")
        self.assertEqual((code, blue["state"], config.exists()), (240, "draining", True))
        self.assertIn("is needed for jobs 7, 8; it takes nothing new now.", err)
        self.pool.jobs.clear()
        mine = config.read_text()
        config.write_text(json.dumps({**json.loads(mine), "coordinator": "http://elsewhere:1"}))
        self.assertIn("belongs to blue of http://elsewhere:1", self.client("remove", "blue")[2])
        config.write_text(mine)
        (self.base / "ws/a").mkdir(parents=True)
        (self.base / "ws/a").chmod(0o500)
        code, out, err = self.client("remove", "blue")
        self.assertEqual((code, out, self.base.exists()), (0, "blue is out of the pool\n", False), err)
        self.assertEqual(self.client("remove", "blue")[0], 0)
        self.assertEqual(blue["state"], "gone")
        self.assertNotIn("blue", self.client("machines")[1] + self.client("top")[1])
        self.assertIn("blue", self.client("machines", "blue")[1])

    def test_a_machine_the_pool_made_is_the_pools_to_delete(self):
        self.client("add", "dev@blue.example", "--name", "blue", "--projects", "a/b")
        self.pool.machines["blue"].update(kind="eng16", permissions={"start": True, "stop": True, "delete": True})
        self.pool.jobs[7] = {"id": 7, "state": "running", "machine": "blue"}
        code, out, _ = self.client("remove", "blue")
        self.assertEqual((code, self.pool.machines["blue"]["state"], (self.base / "config.json").exists()), (0, "draining", True))
        self.assertIn("deletes it once nothing needs what is on it", out)

    def test_a_wait_outlives_the_coordinators_start(self):
        """The machine was left half taken out when the coordinator was replaced in the wait's second hour."""
        asked, away = [], ClientError(UNREACHABLE, "the coordinator does not answer")

        def needed(link, name, state):
            asked.append(state)
            if len(asked) == 2:
                raise away
            return [7] if len(asked) < 4 else []
        link = mock.Mock(url="http://pool", call=mock.Mock(return_value={}))
        with mock.patch.object(install, "_needed", needed), mock.patch.object(install.time, "sleep"), \
                mock.patch.object(install, "listed", lambda link: [{"name": "blue", "state": "draining", "ssh": "dev@blue"}]), \
                mock.patch.object(install, "order", lambda *a, **k: {"said": "removed"}), contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            install.remove(link, mock.Mock(machine="blue", wait="1h"))
            self.assertEqual(len(asked), 4)
            asked.clear()
            with self.assertRaises(ClientError):
                install.remove(link, mock.Mock(machine="blue", wait=None))

    def test_a_machine_follows_its_coordinator_to_another_address(self):
        self.client("add", "dev@blue.example", "--name", "blue", "--projects", "a/b")
        config = self.base / "config.json"
        config.write_text(json.dumps({**json.loads(config.read_text()), "coordinator": "http://before:1"}))
        self.pool.machines["blue"]["heard"] = time.time()        # which bars a new token
        code, out, err = self.client("add", "dev@blue.example", "--name", "blue")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(config.read_text()), {"coordinator": self.pool.url, "name": "blue", "token": "runner-token"})

    def test_a_name_is_not_taken_over_by_another_machine(self):
        asked = self.pool.machines["blue"] = {"name": "blue", "state": "open", "ssh": "dev@blue.example", "projects": "all",
                                              "heard": time.time() - 3600}
        before = dict(asked)

        def add(*more):
            return self.client("add", "dev@green.example", "--name", "blue", *more)
        for more in ((), ("--renew",)):         # a slip of the name, on a machine that has no runner yet
            code, out, err = add(*more)
            self.assertEqual((code, out), (240, ""))
            for words in ("blue is another machine", "a name of its own", "devcloud machines blue --state out", "--replace"):
                self.assertIn(words, err)
            self.assertEqual(asked, before)
            self.assertFalse((self.base / "config.json").exists())
        # Said to be gone, it is still the coordinator who knows whether it is.
        asked["heard"] = time.time()
        code, _, err = add("--replace")
        self.assertEqual(code, 240)
        self.assertIn("blue was heard a moment ago. Take it out with: devcloud machines <name> --state out", err)
        self.assertFalse((self.base / "config.json").exists())
        asked["heard"] = time.time() - 3600
        self.assertEqual(add("--replace")[0], 0)
        self.assertEqual((asked["renew"], asked["ssh"]), (True, "dev@green.example"))
        # One that was taken out gives its name away.
        (self.base / "config.json").unlink()
        asked["state"] = "out"
        self.assertEqual(add()[0], 0)

    def test_what_goes_wrong_says_what_to_do(self):
        def add(*more):
            code, out, err = self.client("add", "dev@blue.example", "--name", "blue", *more)
            self.assertEqual(out, "")
            return code, err
        self.assertIn("--projects all", add()[1])
        (self.remote / "down").touch()
        code, err = add("--projects", "all")
        self.assertEqual(code, 241)
        self.assertIn("Try: ssh dev@blue.example", err)
        self.assertEqual(self.pool.machines, {})        # nothing that would be waited for
        (self.remote / "down").unlink()
        self.base.mkdir(parents=True)
        (self.base / "refuse").touch()
        code, err = add("--projects", "all")
        self.assertEqual(code, 240)
        self.assertIn("as root: loginctl enable-linger dev", err)
        (self.base / "refuse").unlink()
        self.heard = False
        code, err = add("--wait", "1")
        self.assertEqual(code, 241)
        self.assertIn("--renew", err)
        code, _, err = self.client("add", "dev@blue.example", "--name", "red", "--projects", "all")
        self.assertIn("already as blue: use --name blue", err)

    def test_a_machine_without_a_python(self):
        with mock.patch.object(install, "FIND", install.FIND.replace("python3", "nopython3")):
            code, _, err = self.client("add", "dev@blue.example", "--name", "blue", "--projects", "all")
        self.assertEqual(code, 240)
        self.assertIn("no Python 3.10 or later", err)

    def test_the_coordinators_machine_and_this_macs_settings(self):
        self.settings.unlink()
        listen = self.pool.url.removeprefix("http://")
        code, out, err = self.client("pool", "coordinator", "dev@head.example", "--listen", listen)
        self.assertEqual(code, 0, err)
        self.assertIn(f"runs at {self.pool.url}", out)
        self.assertEqual(json.loads(self.settings.read_text()), {"url": self.pool.url, "token": TOKEN})
        self.assertEqual(stat.S_IMODE(self.settings.stat().st_mode), 0o600)
        base = self.remote / "home/.local/share/devcloud-pool-coord"
        calls = [json.loads(line) for line in (base / "calls").read_text().splitlines()]
        state = str(base / "state")
        self.assertEqual(calls[0], ["install", "--dir", state, "--listen", listen])
        self.assertEqual(calls[1][:5], ["admin", "--dir", state, "token", "client"])
        self.assertNotIn(TOKEN, out + err + (self.remote / "argv").read_text())
        # Again: an update, with the token this Mac has.
        self.assertEqual(self.client("pool", "coordinator", "dev@head.example", "--listen", listen)[0], 0)
        self.assertEqual(len((base / "calls").read_text().splitlines()), 3)
        # One whose token is refused gets another, and what was there is kept beside.
        self.settings.write_text(json.dumps({"url": self.pool.url, "token": "old"}))
        code, _, err = self.client("pool", "coordinator", "dev@head.example", "--listen", listen)
        self.assertEqual((code, json.loads(self.settings.read_text())["token"]), (0, TOKEN), err)
        self.assertTrue(pathlib.Path(f"{self.settings}.before").exists())

    def test_ssh(self):
        self.pool.machines["blue"] = {"name": "blue", "ssh": "dev@blue.example"}
        for argv, sent in ((["blue"], ["ssh", "--", "dev@blue.example"]),
                           (["blue", "--", "nvidia-smi | head -3"], ["ssh", "--", "dev@blue.example", "nvidia-smi | head -3"]),
                           (["blue", "--", "ls", "a b"], ["ssh", "--", "dev@blue.example", "ls 'a b'"])):
            with mock.patch.object(login.os, "execvp") as ran:
                self.client("ssh", *argv)
            ran.assert_called_once_with("ssh", sent)
        self.pool.machines["dcp-big-7"] = {"name": "dcp-big-7", "ssh": "dev@100.0.0.7", "cloud": {"name": "dcp-big-7"}}
        with mock.patch.object(login.os, "execvp") as ran:
            self.client("ssh", "dcp-big-7", "--", "ls")
        sent = ran.call_args[0][1]
        self.assertEqual((sent[-3:], "HostKeyAlias=dcp-big-7" in sent), (["--", "dev@100.0.0.7", "ls"], True))
        self.assertIn("there are: blue", self.client("ssh", "red")[2])
