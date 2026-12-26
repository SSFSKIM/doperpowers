"""The runner of the devcloud pool: takes grants, prepares, launches, measures, reports, and keeps workspaces and outputs
(docs/doperpowers/specs/2026-12-27-devcloud-pool-protocol.md, "The grant's life, exactly").

`loop.py` is the program; `supervise.py` the one process per attempt that outlives it; `record.py` what the two agree on
in an attempt's directory."""
