"""What became of a subject, judged from the files of both machines (README.md):

    judge.py <run> [--at <epoch>] [--only agents,messages,…] [--cut D:1,…] [--json]

Each judge answers {"ok", "why": [plain sentences], "facts"}. None asks the session anything: what it still
knows shows in its own script, since every loop ends with its codeword. `--at` is the
moment a move began (its journal's), for the judges that compare before and after; `--cut` names commands that were
rightly ended by the limit.

    legs        every move that was asked for came out as `run.py --expect` said, both ends' journals say so, the fault
                asked for was there while it was under way, and the session is where those moves put it
    agents      every loop went on: each logged step ran once, whole, somewhere, in order; each said its codeword at its
                end; each report stands once in the conversation of the agent that launched it, and in no other
    messages    every message is in the conversation of the loop it was sent to, once, and each writer's in order
    copies      no two processes held the session at once, or only one of them did anything (commands, model steps)
                and each machine was sampled all along (GAP_S)
    standstill  the longest time in which no loop did anything, and each loop's own
    steps       model steps a loop, calls answered as not run, compactions
    cache       whether each loop's first request on the new machine begins as its last on the old one, and what it read
                from the cache
    history     the conversation at A, kept, is byte for byte the beginning of the one at B, for every loop
    trees       the run's worktrees are equal at both ends
    options     the options in effect, the permission mode changed before the move, are the same after it
    clean       what the first move kept is cleaned away while the session lives there by it, and refused once it moved on
    views       what `sminos list` of all three machines says of where the session lives
    asks        the question answered once, what became of the task told once to the agent that gave it, the scheduled
                prompt fired once each time it was due
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import time

import common as C
import look
import subject
import trees

NOTE = re.compile(r"\[note ([a-z]+-[0-9a-f]+:[a-z-]+:[A-Za-z-]+:\d+)\]")
GAP_S = 10     # the longest a machine's sampler may have seen nothing: a second process of the session for less than that would do little
READ = ("queued_command", "plugin_note", "peer_message", "agent_message")   # attachments the model is given as words


def epoch(ts):
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()


def collect(d, dest=None):
    """The run's files from both machines, below live/out/<run>/<machine>/ as they lie under the root."""
    out = dest or os.path.join(C.LIVE, "out", d["run"])
    shutil.rmtree(out, ignore_errors=True)
    got = {}
    for key in ("a", "b"):
        m = C.machines()[key]
        sid = d["session"]
        listing = m.sh("cd %s && ls -d h/.claude/projects/*/%s.jsonl h/.claude/projects/*/%s s/moved/%s acts/%s.jsonl "
                       "run/samples.jsonl run/writers/%s.jsonl 2>/dev/null; true" % (shlex.quote(m.root), sid, sid, sid, sid, d["run"]))
        here = os.path.join(out, m.name)
        m.fetch([os.path.join(m.root, p) for p in listing.split("\n") if p], here)
        ts = [p for p in glob.glob(os.path.join(here, "h/.claude/projects/*/%s.jsonl" % sid))]
        got[m.name] = {"dir": here, "transcript": max(ts, key=os.path.getsize) if ts else None,
                       "acts": os.path.join(here, "acts", sid + ".jsonl"),
                       "samples": [s for s in C.lines(os.path.join(here, "run", "samples.jsonl")) if s["session"] == sid],
                       "rounds": [s["at"] for s in C.lines(os.path.join(here, "run", "samples.jsonl")) if "round" in s],
                       "writers": list(C.lines(os.path.join(here, "run", "writers", d["run"] + ".jsonl")))}
    return got


class Case:
    def __init__(self, d, at=None, cut=()):
        self.d, self.at, self.cut = d, at, set(cut)
        self.got = collect(d)
        homes = [n for n, g in self.got.items() if g["transcript"]]
        # after a move the one conversation in place is at the home; A's is kept behind the fence
        self.home = max(homes, key=lambda n: os.path.getsize(self.got[n]["transcript"])) if homes else None
        self.loops = look.loops_of(self.got[self.home]["transcript"]) if self.home else {}
        self.rows = {a: list(C.lines(x["path"])) for a, x in self.loops.items()}
        self.names = {**d.get("agents", {}), "main": "main"}
        self.acts = {}
        for g in self.got.values():
            for who, st in look.acts_of(g["acts"]).items():
                for step, runs in st.items():
                    self.acts.setdefault(who, {}).setdefault(step, []).extend(runs)

    def read_by(self, loop):
        """[(place, time, text)] of what the loop was given to read as words: its user rows and the attachments that
        carry a message. The engine's queue notes, its request logs and a plugin's notices to the terminal are not."""
        out = []
        for i, row in enumerate(self.rows.get(loop, [])):
            t = row.get("timestamp")
            if row.get("type") == "user" and not row.get("isCompactSummary"):
                out.append((i, t, "\n".join(look.text_of(b) for b in look.content(row))))
            a = row.get("attachment")
            if isinstance(a, dict) and a.get("type") in READ:
                c = a.get("content") if a.get("content") is not None else a.get("prompt")
                out.append((i, t, c if isinstance(c, str) else json.dumps(c, ensure_ascii=False)))
        return out

    def said_by(self, loop):
        return ["\n".join(b.get("text") or "" for b in look.content(r) if b.get("type") == "text") + "\n" +
                "\n".join("SubagentHandback " + json.dumps(b.get("input"), ensure_ascii=False) for b in look.content(r)
                          if b.get("type") == "tool_use" and b.get("name") == "SubagentHandback")
                for r in self.rows.get(loop, []) if r.get("type") == "assistant"]

    # ------------------------------------------------------------ the judges

    def agents(self):
        why, facts = [], {}
        kills = [f["on"] for f in (x.get("fault") or {} for x in self.d.get("legs") or ()) if f.get("killed") and f["asked"].startswith("kill-engine")]
        for who, n in self.d["acts"].items():
            runs, whole, never = self.acts.get(who, {}), [], []
            for i in range(1, n + 1):
                r = runs.get(str(i), [])
                key = "%s:%d" % (who, i)
                if not r:
                    never.append(i)
                elif key in self.cut and [bool(x["ended"]) for x in sorted(r, key=lambda x: x["begun"])] == [False, True]:
                    whole.append(max(r, key=lambda x: x["begun"]))      # told that it was cut, and made again: its own choice
                elif len(r) == 2 and any(r[0]["begun"] - 1 < k < (r[0]["ended"] or k + 1) for k in kills):
                    whole.append(r[1])      # the engine died under it and says its outcome is unknown: the agent made it again
                elif len(r) > 1:
                    why.append("%s ran %d times (%s)" % (key, len(r), ", ".join(x["host"] + ("" if x["ended"] else ", cut")
                                                                              for x in sorted(r, key=lambda x: x["begun"]))))
                elif not r[0]["ended"] and key not in self.cut:
                    why.append("%s was cut on %s" % (key, r[0]["host"]))
                else:
                    whole.append(r[0])
            if never:
                why.append("%s never ran step %s" % (who, spans_of(never)))
            if any(x["begun"] > y["begun"] for x, y in zip(whole, whole[1:])):
                why.append("%s ran its steps out of order" % who)
            facts[who] = {"ran": len(whole), "of": n, "hosts": sorted({x["host"] for x in whole})}
        for name, parent in {**self.d["loops"], "main": None}.items():
            loop, word = self.names.get(name), self.d["words"].get(name)
            if loop not in self.loops:
                why.append("%s has no conversation" % name)
                continue
            mark = "%s-finished" % name
            if name == "main" and self.d["scenario"] in ("asks", "dialog"):
                mark = "answered"
            said = [t for t in self.said_by(loop) if mark in t]
            if not said and parent is None and word:     # the last thing it said, in other words than its script's
                said = [t for t in self.said_by(loop)[-1:] if word in t]
            if not said:
                why.append("%s never said it finished" % name)
            elif mark != "answered" and word not in " ".join(said):
                why.append("%s finished without its codeword" % name)
            if parent is None or not said:
                continue
            # An agent written to after its end runs again and reports again, so its reports are counted, not taken for one.
            made = sum(1 for t in said if 'SubagentHandback {"' in t) or 1
            for other_name, other in self.names.items():
                n = sum(1 for _, _, t in self.read_by(other) if mark in t and self.reports(t, name))
                if other_name == parent and n != made:
                    why.append("%s reported %d time(s), and %s read %d" % (name, made, parent, n))
                if other_name not in (parent, name) and n and not self.above(other_name, parent):
                    why.append("%s's report reached %s, which did not launch it" % (name, other_name))
        return why, facts

    def reports(self, text, name):
        """A hand-back of that agent itself, not another's that quotes it: its id heads the frame."""
        aid = self.names[name]
        return bool(re.search(r"(<agent-message from=\"%s\"|<task-id>%s</task-id>)" % (aid, aid), text))

    def above(self, name, of):
        while of in self.d["loops"]:
            of = self.d["loops"][of]
            if of == name:
                return True
        return False

    def messages(self):
        why, facts = [], {}
        sent = [m for g in self.got.values() for m in g["writers"]]
        # What has a place in the log is owed, whatever the sender was told of the first try.
        taken = lambda m: not m["code"] or bool(m["refs"])  # noqa: E731
        bad = [m for m in sent if not taken(m)]
        if bad:
            why.append("%d message(s) were not taken by sminos, the first: %s: %s" % (len(bad), bad[0]["id"], bad[0]["said"]))
        for (writer, target, loop) in sorted({(m["writer"], m["target"], m["loop"]) for m in sent}):
            mine = [m["id"] for m in sent if (m["writer"], m["target"]) == (writer, target) and taken(m)]
            seen = [i for _, _, t in self.read_by(loop) for i in NOTE.findall(t) if i in set(mine)]
            lost, twice = [i for i in mine if i not in seen], sorted({i for i in seen if seen.count(i) > 1})
            label = "%s to %s" % (writer, target)
            if lost:
                why.append("%s: %d of %d never arrived: number %s" % (label, len(lost), len(mine),
                                                                     spans_of(int(i.rsplit(":", 1)[1]) for i in lost)))
            if twice:
                why.append("%s: arrived more than once: number %s" % (label, spans_of(sorted(int(i.rsplit(":", 1)[1]) for i in twice))))
            nums = [int(i.rsplit(":", 1)[1]) for i in dict.fromkeys(seen)]
            if nums != sorted(nums):
                why.append("%s: out of order: %s" % (label, " ".join(map(str, nums))[:300]))
            elsewhere = {n for n, x in self.names.items() if x != loop
                         for _, _, t in self.read_by(x) for i in NOTE.findall(t) if i in set(mine)}
            if elsewhere:
                why.append("%s: read by %s as well" % (label, ", ".join(sorted(elsewhere))))
            facts[label] = {"sent": len(mine), "read": len(set(seen))}
        if not sent:
            why.append("nobody wrote to it")
        return why, facts

    def doings(self, name=None):
        """[(time, loop, what)]: every step of a model and every logged command of the run's loops, since it began."""
        out = []
        for loop, rows in self.rows.items():
            for r in rows:
                if r.get("type") == "assistant" and r.get("timestamp") and r.get("requestId"):
                    out.append((epoch(r["timestamp"]), loop, "step"))
        by = {v: k for k, v in self.names.items()}
        for who, st in self.acts.items():
            for runs in st.values():
                for x in runs:
                    out += [(x[k], self.names.get(who, who), "%s on %s" % (k, x["host"])) for k in ("begun", "ended") if x[k]]
        return sorted((t, by.get(a, a), w) for t, a, w in out
                      if t >= self.d["started"] and (a in by or a in self.names) and (name is None or by.get(a, a) == name))

    def copies(self):
        why, facts, spans = [], {}, []
        last = max((t for t, _, _ in self.doings()), default=self.d["started"])
        for host, g in self.got.items():
            open_ = {}
            for s in g["samples"]:
                here = {(p["pid"], p["start"]) for p in s["procs"]}
                for p in here:
                    open_.setdefault(p, [host, p[0], s["at"], s["at"]])[3] = s["at"]
                if len(here) > 1:
                    facts.setdefault("two on " + host, []).append(s["at"])
            spans += list(open_.values())
            seen = [t for t in g["rounds"] if self.d["started"] <= t <= last]
            for x, y in zip([self.d["started"], *seen], [*seen, last]):
                if y - x > GAP_S:
                    why.append("%s was not sampled from %s to %s" % (host, hm(x), hm(y)))
        spans.sort(key=lambda x: x[2])
        facts["processes"] = ["%s pid %d, %s to %s" % (h, p, hm(x), hm(y)) for h, p, x, y in spans]
        for i, x in enumerate(spans):
            for y in spans[i + 1:]:
                lo, hi = max(x[2], y[2]) + 1, min(x[3], y[3]) - 1
                if lo >= hi:
                    continue
                did = {h: self.done_at(h, lo, hi) for h in {x[0], y[0]}}
                facts.setdefault("two at once", []).append("%s pid %d and %s pid %d for %.0f s: %s" % (
                    x[0], x[1], y[0], y[1], hi - lo, ", ".join("%d on %s" % (n, h) for h, n in sorted(did.items()))))
                # A gated copy beside the one that works is the design; two that work, or two on one machine, are not.
                if all(did.values()):
                    why.append("%s pid %d and %s pid %d both held it from %s to %s and worked" % (
                        x[0], x[1], y[0], y[1], hm(lo), hm(hi)))
        hosts = [(r["begun"], r["host"]) for st in self.acts.values() for rs in st.values() for r in rs]
        turns = [h for _, h in sorted(hosts)]
        changes = sum(1 for p, q in zip(turns, turns[1:]) if p != q)
        facts["commands changed machine"] = changes
        if changes > self.d.get("moves", 0):
            why.append("commands were begun on both machines by turns (%d changes)" % changes)
        if not spans:
            why.append("no sample shows a process of it: was the sampler on?")
        return why, facts

    def done_at(self, host, lo, hi):
        """Model steps and commands begun on that machine between two times: a machine's own files are written by the
        process there alone, and what a move copied is older than the copy's process."""
        g = self.got[host]
        steps = 0
        for x in look.loops_of(g["transcript"]).values() if g["transcript"] else ():
            steps += sum(1 for r in C.lines(x["path"]) if r.get("type") == "assistant" and r.get("requestId")
                         and lo < epoch(r["timestamp"]) < hi)
        return steps + sum(1 for st in self.acts.values() for rs in st.values() for r in rs
                           if r["host"] == host and lo < r["begun"] < hi)

    def standstill(self):
        every = self.doings()
        gaps = sorted(((b[0] - a[0], a, b) for a, b in zip(every, every[1:])), reverse=True)
        facts = {}
        if gaps:
            g, a, b = gaps[0]
            facts["longest, all loops"] = "%.0f s, from %s (%s %s) to %s (%s %s)" % (g, hm(a[0]), a[1], a[2], hm(b[0]), b[1], b[2])
        for name in self.names:
            mine = self.doings(name)
            pair = max(((b[0] - a[0], a[0]) for a, b in zip(mine, mine[1:])), default=None)
            if pair:
                facts[name] = "%.0f s from %s" % (pair[0], hm(pair[1]))
        if self.at:
            before = [e for e in every if e[0] <= self.at]
            after = [e for e in every if e[0] > self.at]
            facts["around the move"] = "%.0f s" % max([b[0] - a[0] for a, b in zip(before[-1:] + after, after)] or [0])
        return [], facts

    def steps(self):
        facts = {}
        for name, loop in self.names.items():
            x = self.loops.get(loop)
            if x is None:
                continue
            again = sum(1 for r in self.rows[loop] if r.get("type") == "user" for b in look.content(r)
                        if b.get("type") == "tool_result" and len(look.text_of(b)) < 1500
                        and re.search(r"was not run|not been run", look.text_of(b)))
            facts[name] = {"steps": x["steps"], "answered not run": again, "compactions": x["compactions"]}
        return [], facts

    def legs(self):
        """Every move that was asked for came out as it should have, by both ends' journals; what was to be broken was
        broken while it was under way; and the session is where those moves, not what is seen, put it."""
        why, facts, at, legs = [], {}, self.d["on"], self.d.get("legs") or []
        if len(legs) != len(self.d.get("asked") or legs) or not legs:
            why.append("%d of %d moves were asked for" % (len(legs), len(self.d.get("asked") or [1])))
        for i, leg in enumerate(legs):
            name = "%s to %s%s" % (leg["from"], leg["to"], " (%d)" % (i + 1) if i else "")
            if leg["from"] != at:
                why.append("%s began at %s, where it did not live" % (name, leg["from"]))
            where = os.path.join(C.LIVE, "out", self.d["run"] + "-move" + (str(i + 1) if i else ""))
            ends = {k: C.read(os.path.join(where, C.machines()[leg[k]].name, "s/moves", "%s.json" % leg.get("op"))) or {}
                    for k in ("from", "to")}
            states = [ends[k].get("state") for k in ("from", "to")]
            facts[name] = "%s, %s" % (" and ".join(str(x) for x in states), (ends["from"].get("undo") or {}).get("why") or "no reason to say")
            if leg["expect"] == "done":
                good, at = leg.get("code") == 0 and states == ["done", "live"], leg["to"]
            else:
                good = leg.get("code") not in (0, None) and states[0] == "undone" and "committed" not in ends["from"].get("at", {})
            if not good:
                why.append("%s should have been %s: exit %s, %s" % (name, leg["expect"], leg.get("code"), states))
            f = leg.get("fault")
            if f:
                facts[name + ", broken"] = {k: v for k, v in f.items() if k not in ("on", "off")}
                span = (min(ends["from"].get("at", {}).values(), default=0), leg.get("until") or 0)
                if f.get("error") or f.get("fired") is False or ("fired" not in f and not span[0] - 60 <= (f.get("on") or 0) < span[1]) \
                        or f.get("free_mb", 0) > 100:
                    why.append("%s: what was to be broken was not: %s" % (name, json.dumps(f)))
        self.should = C.machines()[at].name
        if self.home != self.should:
            why.append("its conversation is at %s, not at %s" % (self.home, self.should))
        elsewhere = [m.name for m in C.machines().values() if m.name != self.should and m.name in self.got
                     and m.local("look", self.d["session"])["pid"]]
        if elsewhere:
            why.append("a process of it runs at %s" % ", ".join(elsewhere))
        return why, facts

    def options(self):
        """The options in effect are those of before the move, the permission mode the one the person had changed to."""
        m = self.d["mode"]
        want = {k: v for k, v in m["pressed"].items() if k not in ("pressed", "screen")}
        why = [] if m["pressed"]["pressed"] and want["permission_mode"] != m["before"]["permission_mode"] else ["the mode was not changed before the move"]
        return why + (["the options are %s, and were %s" % (m.get("after"), want)] if m.get("after") != want else []), {
            "mode": "%s, then %s, and %s after the move" % tuple((x or {}).get("permission_mode") for x in (m["before"], want, m.get("after")))}

    def clean(self):
        got = self.d["clean"]
        may = len(self.d["legs"]) == 1
        return ([] if (got["code"] == 0) == may else ["what the first move kept %s" % (
            "could not be cleaned away" if may else "was cleaned away, though the session moved on since")]), {"said": got["said"]}

    def moved(self):
        """The journals of this session's committed moves, the first one first."""
        got = [r for p in glob.glob(os.path.join(C.LIVE, "out", self.d["run"] + "-move*", "*", "s/moves/*.json"))
               for r in [C.read(p) or {}] if r.get("session") == self.d["session"] and r.get("side") == "source"
               and "committed" in (r.get("at") or {})]
        return sorted({r["op"]: r for r in got}.values(), key=lambda r: r["at"]["stopped"])

    def cache(self):
        """What a loop's first request on the new machine read of what its last one on the old machine had cached. The
        cache is an account's, and each machine's route may be another account's; what is the move's own is that the
        request begins with the old one, row by row, as the engine's record of its requests has them."""
        facts, why, moves = {}, [], self.moved()
        for name, loop in self.names.items():
            steps, sent, held = {}, [], {}
            for r in self.rows.get(loop, []):
                m = r.get("message") or {}
                if r.get("type") == "assistant" and r.get("requestId") and m.get("id") not in steps:
                    steps[m.get("id")] = (epoch(r["timestamp"]), m.get("usage") or {})
                if r.get("type") == "api-request":
                    held[r["id"]] = (held.get(r.get("base")) or [])[:r.get("keep") or 0] + (r.get("tail") or [])
                    sent.append((epoch(r["timestamp"]), r.get("shapeHash"), held[r["id"]]))
            for i, r in enumerate(moves):
                cut, until = r["at"]["stopped"], moves[i + 1]["at"]["stopped"] if i + 1 < len(moves) else 1e12
                after = next((u for t, u in steps.values() if cut < t <= until), None)
                before = [u for t, u in steps.values() if t <= cut][-1:]
                if not after or not before:
                    continue
                f = {"prompt before": sum(before[0].get(k) or 0 for k in ("input_tokens", "cache_read_input_tokens",
                                                                          "cache_creation_input_tokens")),
                     "read after": after.get("cache_read_input_tokens"), "written after": after.get("cache_creation_input_tokens")}
                old, new = [x for x in sent if x[0] <= cut][-1:], [x for x in sent if cut < x[0] <= until][:1]
                if old and new:
                    same = next((n for n, (p, q) in enumerate(zip(old[0][2], new[0][2])) if p != q), min(len(old[0][2]), len(new[0][2])))
                    f["begins as the last one did"] = "%d of %d messages%s" % (
                        same, len(old[0][2]), "" if old[0][1] == new[0][1] else ", with other tools or another system prompt")
                    if same < len(old[0][2]) or old[0][1] != new[0][1]:
                        why.append("%s's first request on %s does not begin with its last one on %s" % (
                            name, r["peer"]["machine"], r["self"]["machine"]))
                facts[name + (" (%d)" % (i + 1) if i else "")] = f
        return why, facts

    def history(self):
        why, facts = [], {}
        for host, g in self.got.items():
            for kept in glob.glob(os.path.join(g["dir"], "s/moved/%s/**/%s.jsonl" % (self.d["session"], self.d["session"])),
                                  recursive=True):
                n = os.path.getsize(kept)
                same = digest(kept, n) == digest(self.loops["main"]["path"], n)
                facts["%s kept %d bytes of main" % (host, n)] = "the beginning of %s's" % self.home if same else "not the beginning"
                if not same:
                    why.append("main's conversation at %s does not begin with the one kept at %s" % (self.home, host))
            if host != self.home:
                for side in glob.glob(os.path.join(g["dir"], "h/.claude/projects/*/%s/subagents/**/agent-*.jsonl"
                                                   % self.d["session"]), recursive=True):
                    aid = os.path.basename(side)[6:-6]
                    n = os.path.getsize(side)
                    if aid not in self.loops or digest(side, n) != digest(self.loops[aid]["path"], n):
                        why.append("agent %s's conversation at %s does not begin with the one left at %s" % (aid, self.home, host))
        if not facts:
            why.append("no kept conversation: it did not move")
        return why, facts

    def trees(self):
        ms = C.machines()
        ids = ",".join(self.d.get("agents", {}).values())
        a, b = (ms[k].local("trees", "snapshot", self.d["run"], ids) for k in "ab")
        if not a or not b:
            return ["no worktree of the run at %s" % " and ".join(n for n, x in (("a", a), ("b", b)) if not x)], {}
        why = trees.differences(a, b, (ms["a"].name, ms["b"].name))
        if self.d.get("clone"):     # what counts as local differs with what each clone has of the remote
            why = [w for w in why if ": local differs" not in w]
        return why, {"compared": sorted(set(a) & set(b))}

    def views(self):
        facts = {}
        for m in C.machines().values():
            code, out = m.run(["sminos", "list", "--json", "--all"], cwd=os.path.join(m.root, "w", "app"))
            try:
                row = next((r for r in json.loads(out) if r["session"] == self.d["session"]), None)
            except ValueError:
                row = {"alias": "?", "machine": "?", "state": "exit %s, %s" % (code, out[-200:])}
            facts[m.name] = "%s, %s, %s" % (row["alias"], row["machine"], row["state"]) if row else "not listed"
        homes = {v.split(", ")[1] if ", " in v else v for v in facts.values()}
        want = getattr(self, "should", self.home)
        return (["the machines do not agree on where it lives: %s" % json.dumps(facts)] if homes != {want} else []), facts

    def asks(self):
        why, facts = [], {}
        picked = self.d["words"]["D"]
        got = [t for _, _, t in self.read_by("main") if "Which fruit?" in t and picked in t and "tool_use" not in t
               and "scripted exercise" not in t]
        facts["the answer read"] = len(got)
        if len(got) != 1:
            why.append("main read the answer to its question %d times" % len(got))
        task = {n: sum(1 for _, _, t in self.read_by(x) if "a task you assigned" in t and "Seen by the person." in t
                       and "<agent-message from" not in t)     # not a report that quotes it
                for n, x in self.names.items()}
        facts["the task's answer read by"] = {n: c for n, c in task.items() if c}
        if facts["the task's answer read by"] != {"B": 1}:
            why.append("what became of the task was not read once by B, which gave it")
        # `*/3`: one firing in each three minutes, a little late as the engine spreads them, from its creation to the last row.
        made = next((epoch(r["timestamp"]) for r in self.rows["main"] if r.get("type") == "assistant"
                     and any(b.get("name") == "CronCreate" for b in look.content(r))), None)
        end = max((epoch(r["timestamp"]) for rs in self.rows.values() for r in rs if r.get("timestamp")), default=0)
        fired = sorted((r["begun"], r["host"]) for r in sum(self.acts.get("cron", {}).values(), []))
        facts["scheduled prompt"] = ["%s on %s" % (hm(t), h) for t, h in fired]
        due = [t for t in range(int((made or end) // 180 + 1) * 180, int(end) - 60, 180)]
        facts["it was due"] = [hm(t) for t in due]
        if not due:
            why.append("the scheduled prompt was never due while it was watched")
        for t in due:
            n = sum(1 for x, _ in fired if t <= x < t + 180)
            if n != 1:
                why.append("the scheduled prompt due at %s fired %d times" % (hm(t), n))
        return why, facts


def digest(path, n):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while n > 0:
            b = f.read(min(n, 1 << 20))
            if not b:
                return "short"
            h.update(b)
            n -= len(b)
    return h.hexdigest()


def spans_of(nums):
    """1, 2, 3, 7 as "1-3, 7"."""
    out = []
    for n in nums:
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return ", ".join("%d" % a if a == b else "%d-%d" % (a, b) for a, b in out)


def hm(t):
    return time.strftime("%H:%M:%S", time.localtime(t))


ALL = ("agents", "messages", "copies", "standstill", "steps", "cache", "history", "trees", "views", "asks")


def judge(d, at=None, only=None, cut=()):
    case, out = Case(d, at, cut), {}
    todo = only or (["legs"] if d.get("legs") else []) + ["agents", "copies", "standstill", "steps", "views"] + (["messages"] if d.get("writers") else []) \
        + (["asks"] if d["scenario"] == "asks" else []) + (["cache"] if at else []) \
        + (["options"] if d.get("mode") else []) + (["clean"] if d.get("clean") else []) \
        + (["history"] if d.get("moves") and (d.get("clean") or {}).get("code") != 0 else []) + (["trees"] if d.get("moves") and d["scenario"] == "trees" else [])
    for name in todo:
        why, facts = getattr(case, name)()
        out[name] = {"ok": not why, "why": why, "facts": facts}
    return out


def show(d, out):
    print("%s (%s, session %s)" % (d["run"], d["scenario"], d["session"][:8]))
    for name, r in out.items():
        print("  %-4s %s" % ("ok" if r["ok"] else "BAD", name))
        for w in r["why"]:
            print("         - " + w)
        for k, v in r["facts"].items():
            print("         %s: %s" % (k, v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)))


def main():
    p = argparse.ArgumentParser(usage=__doc__)
    p.add_argument("run")
    p.add_argument("--at", type=float)
    p.add_argument("--only")
    p.add_argument("--cut", default="")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    d = subject.load(a.run)
    out = judge(d, a.at, a.only.split(",") if a.only else None, [c for c in a.cut.split(",") if c])
    print(json.dumps(out, indent=1, ensure_ascii=False)) if a.json else show(d, out)
    raise SystemExit(0 if all(r["ok"] for r in out.values()) else 1)


if __name__ == "__main__":
    main()
