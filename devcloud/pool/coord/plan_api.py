"""Inputs to plan(now, jobs, machines, history): lists, Unix seconds, wire dictionaries."""

from dataclasses import dataclass, field


@dataclass
class Job:
    id: int
    submission: dict
    submitted: float
    state: str = "queued"  # also granted, running (including unreachable)
    first: bool = False
    turn: int | None = None  # of the jobs somebody put first by their numbers: before all others, in this order
    machine: str | None = None  # where granted/running, or required by a continuation
    workspace: str | None = None  # as above
    gpu: int | None = None
    began: float | None = None
    use: dict = field(default_factory=dict)
    reserve_gb: float | None = None  # what was kept for it at its grant; none: its limit
    reserve_gpu_gb: float | None = None  # of a card's memory, likewise
    full: bool = False  # its whole limit is to be kept for it, whatever runs of its name used
    again: bool = True  # of one that was granted: it is run again where its card has no memory for it
    inputs: list[dict] = field(default_factory=list)  # {machine, path, job}
    refusals: dict = field(default_factory=dict)  # machine -> reason until its next try
    head: float | None = None  # since when a machine has been kept free for it (Decision.head)


@dataclass
class Machine:
    name: str
    facts: dict
    now: dict
    projects: list[str] = field(default_factory=lambda: ["*"])
    state: str = "open"  # open, draining, out
    heard: float | None = None  # Unix seconds, None if never
    workspaces: list[dict] = field(default_factory=list)
    kind: str | None = None
    awaiting_copy: bool = False
    reserved: set = field(default_factory=set)  # also continuations waiting for other jobs
    ready: float | None = None  # on its way up: until when, about; its facts are those of its kind
    goes: bool = False  # the pool switches it off when it is idle
    emptied: float = 0  # since when nothing but exclusive jobs started there, one after the other; 0: something else did last
    away: tuple | None = None  # (what to say, whether it can come back by itself): off, or on its way there


@dataclass
class History:
    project: str
    name: str  # submission.name or submission.command
    seconds: float
    machine: str
    cores: float
    gb: float
    gpu: float = 0
    gpu_gb: float = 0
    asked_cores: float | None = None
    asked_gb: float | None = None
    asked_gpu_gb: float | None = None
    exit: int | None = None


@dataclass
class Decision:
    job: int
    machine: str | None = None  # None means wait, with a wire reason
    reason: dict | None = None
    workspace: str | None = None
    gpu: int | None = None
    finish: float | None = None
    alternatives: list[dict] = field(default_factory=list)
    reserve_gb: float | None = None
    reserve_gpu_gb: float | None = None
    head: bool = False  # what starts on that machine before it has to leave its turn alone
    stretch: float = 1.0  # estimated slowdown from work outside the pool
