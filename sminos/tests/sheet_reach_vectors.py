#!/usr/bin/env python3
"""The vectors both readers of a registration are held to (C6.4's §S1 and §S3, MAWS's
docs/doperpowers/plans/2026-12-01-question-sheet-c6-4-reach.md): the published version-2 example's malformed
neighbours, which each reader passes over without counting alive, and R9's suiting table, case by case.
test_sheet_reach.py reads them in process for `surfaces()` and `suiting()`; tests/mods/test-sheet-step.sh runs this
file and reads its JSON for `surfaceOf`.

    python3 -B sheet_reach_vectors.py        # prints {now, example, neighbours, cases} as JSON

Every registration's pid is 1, a process that runs on any machine, so the full rule's pid check counts it alive.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
SET = os.path.join(os.path.dirname(HERE), "types", "sheet")

with open(os.path.join(SET, "examples", "surface.v2.json"), encoding="utf-8") as f:
    EXAMPLE = json.load(f)
BEAT = EXAMPLE["heartbeatAt"]                  # 2026-12-01T10:00:00.000Z
NOW = "2026-12-01T10:00:05.000Z"               # five seconds after every live heartbeat here
STALE = "2026-12-01T09:59:34.000Z"             # thirty-one seconds before NOW
A, B = "5eed0000-0000-4000-8000-0000000000a1", "5eed0000-0000-4000-8000-0000000000b2"   # projects' ids
REACHED = {"project": A, "private": False}


def v1(name, reach="local", beat=BEAT):
    return {"v": 1, "name": name, "pid": 1, "url": "http://%s.localhost:47590" % name, "reach": reach,
            "heartbeatAt": beat}


def v2(name, projects, beat=BEAT):
    return dict(EXAMPLE, name=name, pid=1, url="https://desk.example/cards/mref-%s" % name, heartbeatAt=beat,
                projects=list(projects))


def neighbours():
    """(why, registration): each the published example with one thing wrong."""
    base = dict(EXAMPLE, pid=1)
    without = dict(base)
    del without["projects"]
    return [
        ("v 3", dict(base, v=3)),
        ("no projects", without),
        ("an extra field", dict(base, machine="mref-0000000000000001")),
        ("reach local with v 2", dict(base, reach="local")),
        ("a url with a query", dict(base, url=base["url"] + "?s=1")),
        ("a url with a fragment", dict(base, url=base["url"] + "#s")),
        ("a url with white space", dict(base, url="https://desk.example/cards/mref 1")),
        ("a url with a no-break space", dict(base, url="https://desk.example/cards/mref\u00a01")),
        ("a url of another scheme", dict(base, url="ftp://desk.example/cards/mref-1")),
        ("a url past 2000 characters", dict(base, url="https://desk.example/" + "a" * 1981)),
        ("257 projects", dict(base, projects=["p%03d" % i for i in range(257)])),
        ("a project id with a /", dict(base, projects=[A, "team/a1"])),
        ("a project id past 64 characters", dict(base, projects=["p" * 65])),
        ("projects that is not a list", dict(base, projects=A)),
        ("a project that is no string", dict(base, projects=[1])),
    ]


def cases():
    """R9's table: {why, files: {file: registration}, remote, facts, surface (the name that suits, or None),
    read (whether the facts are read)}. `facts` is what reach_facts gives, None for could not be read."""
    out = []

    def case(why, files, remote, facts, surface, read):
        out.append({"why": why, "files": files, "remote": remote, "facts": facts, "surface": surface, "read": read})

    case("under SSH a version-1 remote registration does not suit, even beside facts that would reach",
         {"far.json": v1("far", "remote")}, True, REACHED, None, False)
    case("under SSH a version-2 registration that names the project suits",
         {"mawsd-cards.json": v2("mawsd-cards", [B, A])}, True, REACHED, "mawsd-cards", True)
    case("under SSH not when the session is private",
         {"mawsd-cards.json": v2("mawsd-cards", [A])}, True, {"project": A, "private": True}, None, True)
    case("under SSH not when the project is not named",
         {"mawsd-cards.json": v2("mawsd-cards", [B])}, True, REACHED, None, True)
    case("under SSH not when the facts could not be read",
         {"mawsd-cards.json": v2("mawsd-cards", [A])}, True, None, None, True)
    case("under SSH not for a session in no project",
         {"mawsd-cards.json": v2("mawsd-cards", [A])}, True, {"project": None, "private": False}, None, True)
    case("under SSH not for a version-2 registration that names no project",
         {"mawsd-cards.json": v2("mawsd-cards", [])}, True, REACHED, None, True)
    case("under SSH the one of two version-2 registrations that names the project, the facts read once",
         {"a-cards.json": v2("a-cards", [B]), "b-cards.json": v2("b-cards", [A])}, True, REACHED, "b-cards", True)
    case("under SSH a stale version-2 registration is not alive: the facts are not read",
         {"mawsd-cards.json": v2("mawsd-cards", [A], STALE)}, True, REACHED, None, False)
    case("under SSH no registration: the facts are not read", {}, True, REACHED, None, False)
    case("not under SSH a local registration is taken before a version-2 one that sorts first, the facts unread",
         {"zeta.json": v1("zeta"), "mawsd-cards.json": v2("mawsd-cards", [A])}, False, REACHED, "zeta", False)
    case("not under SSH a local registration is taken before a version-1 remote one that sorts first",
         {"alpha.json": v1("alpha", "remote"), "zeta.json": v1("zeta")}, False, REACHED, "zeta", False)
    case("not under SSH mawsd first among the local ones, then by name",
         {"zeta.json": v1("zeta"), "mawsd.json": v1("mawsd"), "alpha.json": v1("alpha")}, False, None, "mawsd",
         False)
    case("not under SSH a version-1 remote registration suits as before",
         {"far.json": v1("far", "remote")}, False, None, "far", False)
    case("not under SSH, no local one alive: a version-2 registration that reaches the session",
         {"mawsd-cards.json": v2("mawsd-cards", [A]), "old.json": v1("old", "local", STALE)}, False, REACHED,
         "mawsd-cards", True)
    case("not under SSH a version-2 registration that does not reach it, then a version-1 remote one",
         {"mawsd-cards.json": v2("mawsd-cards", [B]), "zfar.json": v1("zfar", "remote")}, False, REACHED, "zfar",
         True)
    case("not under SSH a version-2 registration with the facts unknown does not suit",
         {"mawsd-cards.json": v2("mawsd-cards", [A])}, False, None, None, True)
    case("a version-2 registration in a file not named <name>.json is passed over: the facts are not read",
         {"other.json": v2("mawsd-cards", [A])}, True, REACHED, None, False)
    case("a version-1 registration in a file of another name is taken, as it always was",
         {"other.json": v1("zeta")}, False, REACHED, "zeta", False)
    return out


def vectors():
    return {"now": NOW, "reached": REACHED, "example": EXAMPLE, "neighbours": [{"why": w, "registration": r} for w, r in neighbours()],
            "cases": cases()}


if __name__ == "__main__":
    json.dump(vectors(), sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
