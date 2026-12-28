# The live rig for moving a session

Real sessions, real machines, nobody's work: two isolated stacks at the same absolute path on two machines, each with its
own HOME, engine config, sminos store, plugin tree and `sminos daemon run`, their project logs joined by a relay between
two endpoint stand-ins (`tests/endpoint_standin.py`), and a third small home as a third machine. It spends model calls
(Haiku at low effort), so it runs by hand and is in no gate. The spec is
`docs/doperpowers/specs/2026-12-26-session-move-design.md`; its A1 to A11 are what the scenarios are for.

Everything lies under `~/.local/share/session-move/live/` on each machine (`common.py` has the layout); each root is a
small disk image, so that a disk can be filled for real. `machines.json` there names the machines; it is this person's
and stays out of the repository:

```json
{"a": {"name": "rig-a", "ssh": null, "python": "<3.10+>", "claude": "<engine binary>", "disk_gb": 12, "hosts": {"rig-b": "<how a reaches b by ssh>"}},
 "b": {"name": "rig-b", "ssh": "<how this machine reaches b>", "python": "…", "claude": "…", "disk_gb": 8, "hosts": {"rig-a": "<how b reaches a>"}},
 "c": {"name": "rig-c", "ssh": null, "dir": "c", "python": "…", "claude": "…", "disk_gb": 0, "hosts": {}}}
```

`endpoint` in a machine's entry adds fields to its stand-in (`capabilities`, for one); `env` adds to its environment.
A session signs in as any session of that machine does: the model route is read from the owner's settings when a process
starts, and is written nowhere.

## A Linux machine

A machine whose entry has `container` is a Linux container on the machine that controls the rig (`container.py`, `linux/`):

```json
{"b": {"name": "rig-l", "ssh": "rig-l", "container": {"engine": "<the version the Macs run>"}, "python": "/usr/bin/python3",
       "claude": "/opt/claude/claude", "disk_gb": 8, "hosts": {"rig-a": "rig-a"}}}
```

with `"hosts": {"rig-l": "rig-l"}` at the others. Such a rig has a live folder of its own: `RIG_LIVE=~/.local/share/session-move/linux`
before every command, the name short because of the sockets below it, and `machines.json` there.

- Docker Desktop is started by hand, with its memory limited first (4 GB does for one session): its default is half the
  machine's. `up` builds the image (Ubuntu 24.04, this user's name, uid and home path, /private/tmp as a link to /tmp, the
  engine's own Linux build), runs it, and `down` removes the container. Its home is a volume and stays, until `down --wipe`.
- The root is a filesystem of its own there too, ext4 in a file (`"fs": "xfs"` for one that makes instant copies), which the
  container's first program mounts: hence `--privileged`, inside docker's own virtual machine. `rig.py disk` fills it.
- ssh goes both ways with keys made for this rig under its live folder: into the container by a port on this machine's
  loopback (`port`, 2222), back by an sshd of the rig's own, run as this user on another (`back_port`, 2223), up only while
  the rig is. ~/.ssh is not written to.
- The model route is this person's, with 127.0.0.1 named as `host.docker.internal`; it is put into the container's memory at
  each `up`, and is in no image, argument or file on a disk. A container started without `up` has none.
- The clock's zone is this machine's (`timezone`), so that a prompt scheduled by the clock is due when it was meant.
- `back_timezone` (say `Pacific/Kiritimati`) gives what runs on this machine by way of the container's ssh another zone than the
  machine's: a command left here is then followed as on a laptop that has travelled.
- Not shown by it: systemd, another CPU, a real hub, distance.

## Commands

```
rig.py up                            both Macs and the third home; `down` ends all of it by pid, `down --wipe` removes it
rig.py status
rig.py sync-plugin <commit>          the sminos under test, installed on every machine as a plugin
rig.py sync-rig                      after a change in this directory
rig.py cut|restore log [a|b|c …]     the project log between the machines
rig.py cut|restore ssh               ssh between the machines, for the mover and the sessions; the rig keeps its own
rig.py disk b 40 | rig.py disk b free
rig.py mcp on|off                    real MCP servers in the sessions started from then on (npx)
rig.py sh a '<command>'              in that machine's environment: `sminos list`, `claude agents`, …

run.py <scenario> --on a --do none|restart|move [--to b] [--writers] [--limit 60] [--fault …]    one run, judged
subject.py start <scenario> --on b ; subject.py look|stop|resume <run>
writers.py start <run> --from a,b --to main,D --channel ; writers.py stop <run>
judge.py <run> [--at <epoch>] [--only …]
```

`ssh rig-b` inside the rig reaches the other machine *in its rig environment* (`shim.py` stands first on PATH), so the
mover needs no switch to be tested: git, rsync and `ssh` go the way they go for a person.

## Which run shows what

| Spec | Run |
|---|---|
| A1 | `run.py mixed --writers --do move`, from a and from b |
| A2 | `run.py compacted --do move`; the options in effect: `run.py plain --do move --mode` |
| A3 | `run.py commands --do move --limit 60 --cut D:1` |
| A4 | `run.py trees --do move`, also with `--clone newer` and `--clone older`; `refusals.py` for what the check refuses |
| A5 | `run.py mixed --writers --do move --scale 2`, `run.py asks --do move`, `run.py due --do move --fault fault:a.write.offered.after:pause=200` |
| A6 | `run.py big --do move`; `--scale` below 1 makes it smaller |
| A7, live part | `--fault cut-ssh:<state>:<seconds>`, `disk:<state>:<seconds>`, `cut-log`, `kill-engine[:middle\|:reported]`, `kill-commands` (with `commands`: the commands die with the engine), `fault:<point>:<kill\|pause=45>` (sminos_move_journal's points) with any of them; `--expect undone` where the session is to go on at A |
| A8 | `run.py mixed --writers --do move --to b,a,b --scale 2`, `run.py trees --do move --to b,a`, also with `--clean` (refused then; done with one move); `refusals.py` for the worktree changed meanwhile |
| A9, A10 | `run.py plain --spawned --scale 12 --do move --keep --wait 5` (its scripts are not done then, which is what is BAD), then `left.py <run>` |
| A11 | the `cache` judge of any moved run; `--to b,a,b` shows a machine finding again what it had cached itself |

`run.py … --do none` is the measure of a session left alone, `--do restart` of one the engine itself stopped and started:
the judges are content with the first and not with the second, which is how they are known to see anything.

## Limits

- The stand-ins are no hub: they bind no session to a machine and admit everything, so the hub's part of the `moved`
  contract (X1), MAWS's views and the app are not shown here. Nor do they carry calls from machine to machine: a spawn or
  a stop from another machine ends at them.
- What a copy that was taken away again had asked a model is gone with its conversation; its commands are still in
  its machine's `acts/`.
- A prompt cache is an account's. Where each machine's route ends at another account (a gateway of its own, say), the first
  request after a move reads nothing and writes the whole prompt, however equal the requests are.
- One person's machines, one organisation, no guards of other plugins: only sminos is installed.
- An agent that is written to after its end runs again and reports again, in any session. The writers are therefore
  stopped before the agents' scripts end (`--write-for`).
- A model may leave its script. A judge's complaint is read against the conversation before it is believed.
