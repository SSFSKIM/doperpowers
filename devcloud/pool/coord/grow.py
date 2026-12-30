"""Which machines to start or make, as a pure function of what the planner sees.

The planner's own answer is the measure: with one more machine, ready when such a machine is ready, how much sooner do the
jobs end that somebody waits for? A machine already on its way is in that plan with its capacity, so work it can take in
time never asks for a second one. Background work that has waited for long asks in the same way, by itself, for one machine; the
caller sees to it that there is no more than one up for it."""

import dataclasses

from .plan import ASIDE_S, plan
from .plan_api import Machine

LEAST_S = 120       # sooner, summed over the jobs, for a machine to be worth starting
LEAST_ONE_S = 60    # and for one of them at least
NOWHERE_S = 3600    # what it is worth to a job that no machine there is can take
ALIKE = .8          # of the best gain: then the machine that exists, then the cheaper one
AT_ONCE = 8


@dataclasses.dataclass
class Option:
    what: str                   # start, create
    name: str                   # the machine's, or the kind's
    machine: Machine            # as it would be, with `ready`
    price: float = 0
    left: int = 1 << 30         # how many more of it there may be
    after: float = 0            # only for a job that has waited so long


def _ends(now, jobs, machines, history, planner, background):
    waited_for = {j.id for j in jobs if j.state == "queued" and bool(j.submission.get("background")) == background
                  and (not background or now - j.submitted >= ASIDE_S)}
    return {d.job: d.finish for d in planner(now, jobs, machines, history) if d.job in waited_for}


def _with(machines, more):
    return [*(m for m in machines if m.name != more.name), more]


def _gains(before, after):
    return {job: NOWHERE_S if before[job] is None else before[job] - end for job, end in after.items()
            if end is not None and (before[job] is None or before[job] > end)}


def grow(now, jobs, machines, history, options, planner=plan, background=False):
    """[(option, the jobs it is for)…], the most useful first. No input is changed."""
    machines, options, found = list(machines), list(options), []
    waited = {j.id: now - j.submitted for j in jobs}
    before = _ends(now, jobs, machines, history, planner, background)
    while before and options and len(found) < (1 if background else AT_ONCE):
        tried = []
        for option in options:
            more = dataclasses.replace(option.machine, name=f"{option.name}+{len(found)}" if option.what == "create" else option.name)
            after = _ends(now, jobs, _with(machines, more), history, planner, background)
            gains = _gains(before, after)
            total = sum(gains.values()) - sum(max(0, after[job] - end) for job, end in before.items()
                                              if end is not None and after.get(job) is not None)
            helped = [job for job, gain in gains.items() if gain >= LEAST_ONE_S]
            if total >= LEAST_S and any(waited[job] >= option.after for job in helped):
                tried.append((total, option, more, after, helped))
        if not tried:
            break
        best = max(total for total, *_ in tried)
        _, option, more, before, helped = min((t for t in tried if t[0] >= ALIKE * best),
                                              key=lambda t: (t[1].what == "create", t[1].price, -t[0], t[1].name))
        machines = _with(machines, more)
        found.append((option, helped))
        options = [dataclasses.replace(o, left=o.left - 1) if o is option else o for o in options]
        options = [o for o in options if o.left > 0 and not (o.what == "start" and o.name == option.name)]
    return found
