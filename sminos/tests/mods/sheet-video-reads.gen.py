#!/usr/bin/env python3
"""Writes sheet-video-reads.ts beside this file (a mod's test loads no JSON file, so each act is a JSON line in a TS
module, as gate-fixture.ts holds its rows): what M0's probe recorded of each Read act the sheet's video route
meets (C9's Track V; docs/doperpowers/plans/2026-12-06-question-sheet-c9-sminos.md, M4's decisions: the harness's Read
answers are M0's, byte for byte). It reads MAWS's committed fixtures, which this repository does not hold, so it is
run by hand with the directory that holds them, and its output is committed:

    python3 -I sminos/tests/mods/sheet-video-reads.gen.py <MAWS>/spikes/protocol-probe/fixtures/qsheet

For each act of the MAWS-run cells (`qsheet-c9-<cell>.jsonl`) and the terminal's (`qsheet-c9-t-<cell>.ndjson`) it
keeps the act's spec, the check's answer, the call's answer whole (`callRaw`), `$.fs.stat(path, {resolve: true})`
where the act took it, what the probe read of the session's directories, and every dispatch of the probe module's own
`tool.call` hook on Read inside the act's window: what it was handed, `next.origin`, what `next` returned whole and
`next.trace` with each link's `received` and its `returned` whole. Timings are left out. Nothing is rewritten: the
paths are the probe's scratch paths under /tmp, and the probe module is named `qc9probe` as it was.

It also copies the probe's three recordings (one second of a plain colour, 64x64, made for the probe: MAWS
spikes/protocol-probe/scenarios/pass3/qsheet-c9-files/rec.{mp4,mov,webm}) into sheet-video/ beside this file, which
the suite against the real step copies into the record.
"""
import json
import os
import shutil
import sys

CELLS = [("qsheet-c9-%s.jsonl" % c, c) for c in ("auth", "prov-a", "prov-b", "wd", "wd-allow")] + \
        [("qsheet-c9-t-%s.ndjson" % c, "t-" + c) for c in ("prov-a", "prov-b")]
TRACE_KEYS = ("index", "plugin", "tier", "event", "outcome", "reason", "received")


def frames(path):
    with open(path, encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            frame = row.get("frame", row)
            if isinstance(frame, dict) and frame.get("event") == "qc9_act":
                yield frame


def act(frame):
    rec = frame.get("record") or {}
    out = {"label": frame["spec"]["label"], "spec": {k: v for k, v in frame["spec"].items() if k != "label"}}
    for key, name in (("check", "check"), ("callRaw", "call"), ("statResolved", "stat"), ("dirs", "dirs")):
        if key in rec:
            out[name] = rec[key]
    if "call" in rec and "callRaw" not in rec:
        raise SystemExit("act %s: the call's answer is not kept whole" % frame["n"])
    own = []
    for call in (frame.get("related") or {}).get("ownCalls") or []:
        if "nextRaw" not in call:
            raise SystemExit("act %s: what next returned is not kept whole" % frame["n"])
        trace = []
        for link in call.get("trace") or []:
            if "returnedRaw" not in link and link.get("returned") is not None:
                raise SystemExit("act %s: a link's returned is not kept whole" % frame["n"])
            trace.append(dict({k: link[k] for k in TRACE_KEYS if k in link}, returned=link.get("returnedRaw")))
        own.append({"received": call["received"], "origin": call["origin"], "next": call["nextRaw"], "trace": trace})
    out["own"] = own
    return out


def main(src):
    acts = {}
    for name, cell in CELLS:
        for frame in frames(os.path.join(src, name)):
            acts["%s/%d" % (cell, frame["n"])] = act(frame)
    doc = {
        "provenance": "M0's probe (engine build 2.1.337, 2026-12-06), extracted by sheet-video-reads.gen.py from MAWS "
                      "spikes/protocol-probe/fixtures/qsheet/qsheet-c9-{auth,prov-a,prov-b,wd,wd-allow}.jsonl and "
                      "qsheet-c9-t-{prov-a,prov-b}.ndjson, the recordings in sheet-video/ from "
                      "spikes/protocol-probe/scenarios/pass3/qsheet-c9-files/; the findings are MAWS "
                      "spikes/protocol-probe/findings-qsheet-c9.txt. An act is `<cell>/<n>`, the fixture's own number.",
        "acts": acts,
    }
    out = os.path.join(os.path.dirname(os.path.realpath(__file__)), "sheet-video-reads.ts")
    line = lambda value: json.dumps(value, sort_keys=True, separators=(",", ":"))  # noqa: E731
    with open(out, "w", encoding="utf-8") as f:
        f.write("// Written by `python3 -I sminos/tests/mods/sheet-video-reads.gen.py "
                "<MAWS>/spikes/protocol-probe/fixtures/qsheet`.\n")
        f.write("// %s\n" % doc["provenance"])
        f.write("/** Each act M0 recorded, by `<cell>/<n>`, as one JSON line: the sheet's harness answers Read from "
                "these. */\n")
        f.write("export const READ_ACTS: Readonly<Record<string, string>> = {\n")
        # One act a line, so a diff of a regeneration names the acts that moved.
        f.write("".join("  %s: %s,\n" % (json.dumps(k), json.dumps(line(v))) for k, v in sorted(acts.items())))
        f.write("}\n")
    files = os.path.join(src, "..", "..", "scenarios", "pass3", "qsheet-c9-files")
    here = os.path.join(os.path.dirname(out), "sheet-video")
    os.makedirs(here, exist_ok=True)
    for ext in ("mp4", "mov", "webm"):
        shutil.copyfile(os.path.join(files, "rec." + ext), os.path.join(here, "rec." + ext))
    print("%d acts -> %s; the recordings -> %s" % (len(acts), out, here))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: sheet-video-reads.gen.py <MAWS>/spikes/protocol-probe/fixtures/qsheet")
    main(sys.argv[1])
