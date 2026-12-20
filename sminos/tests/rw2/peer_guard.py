"""Private pins for the controller, its isolated sender, and the scratch RPC executor."""
from pathlib import Path

from observe import proof


def bind(root, identity, version, project, endpoint, env, owner):
    link = proof.load(root / "connected")
    if link["version"] != version:
        raise ValueError("changed-generation")
    proof.write(root / "peer-pin", dict(identity=identity, link=link, project=project, endpoint=endpoint,
                                       home=env["SMINOS_HOME"], rl10=env["SMINOS_RL10"],
                                       socket=env["RW2_SOCKET"], owner=owner))


def verify(root):
    pin = proof.load(root / "peer-pin")
    rl10, link = Path(pin["rl10"]), pin["link"]
    info = proof.load(rl10)
    identity = proof.load(Path(pin["home"]) / "daemon/identity.json")
    if not (identity == pin["identity"] and proof.load(root / "connected") == link
            and rl10.resolve() == rl10 and rl10.stat().st_mtime_ns == link["version"]
            and all(info[k] == link[k] for k in ("pid", "build"))
            and Path(info["socket"]).resolve() == Path(pin["socket"])):
        raise ValueError("invalidated-peer")
    return pin


def welcome(root, door):
    pin = verify(root)
    if not (proof.peer_pid(door.sock) == pin["link"]["pid"]
            and all(door.welcome.get(k) == pin["identity"][k] for k in ("ref", "name"))):
        raise ValueError("changed-peer-welcome")
    return pin


def target(root):
    pin = verify(root)
    if pin["endpoint"] == "real":
        # peer-welcome has no org: the same generation's uplink identity
        # binds it, and the peer socket must belong to that endpoint too.
        import sminos_peer as peer
        with peer.PeerDoorClient(timeout=5) as door:
            return welcome(root, door)
    return pin


def published(root, caller, pin):
    try:
        if (root / ("member-" + caller)).read_text() != pin["link"]["connection"]:
            return False
    except FileNotFoundError:
        return False
    if pin["endpoint"] == "standin":
        return True
    # The endpoint signs lane A listings *after* applying a member. Its
    # file may survive reconnection; require the current member write too.
    listings = proof.load(Path(pin["rl10"]).with_name("listings.json"), {})
    if caller not in listings:
        return False
    body = listings[caller]["record"]["body"]
    fields = body["fields"]
    return (body["session"] == caller and body["machine"] == pin["identity"]["ref"]
            and body["org"] == pin["identity"]["org"] and fields["project"] == pin["project"]
            and fields["lane"] == "A" and pin["owner"] in fields["owners"])
