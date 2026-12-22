# Orchestrating Teams

When a goal is more than one agent and its subagents can carry, run it with
persistent peer threads and act as their technical lead: set direction, keep
the parts coherent, weigh results against the goal, and report settled
progress to your human partner so peers need not.

## Thread or subagent

Choose by responsibility:

- **Persistent thread (`SpawnThread`):** a standing engineering domain, a
  track that will own several PRs or its own executors, work on another
  enrolled machine, or a role your human partner will talk to directly.
- **Subagent (`Agent`, `doperpowers:plan-executor`):** one bounded
  assignment under a session, such as a PR, a spike or a review.

## Shape

- **The living spec is the team's shared picture.** Each peer's opening brief
  names its path and the part it owns; a peer that knows its area but not the
  goal optimizes the area. Give any limit you set on a peer together with
  what ends it, and lift it when that happens.
- **Known parts:** give the composite's substantial children
  (doperpowers:decomposing) a thread each, against its contracts and
  acceptance, and retire each thread once its unit lands and recomposes.
- **Open route:** organize peers around engineering domains (outcomes and
  frontiers rather than directories or tickets), each drawing its next
  attempt from the roadmap. Include an independent research or measurement
  domain when the existing architecture itself is in question.
- **Peers own their domains.** They make local technical calls, spawn their
  own subagents, and settle shared interfaces directly with the peers
  affected.

## Running it on sminos

Put the team in one channel: `sminos channel create <name>`, then
`SpawnThread` with that `channel`. A session that is not a thread (one MAWS
launched, for example) cannot create one: reuse an existing channel, or have
the first spawned peer create it, and coordinate from outside.

What must outlive a session goes in the repository: the spec, shared
contracts, measured results. A message reaches only those it is sent to and
nobody rereads it later, so a finding other peers will need goes in the spec
or a ledger it links.

A thread whose turn has ended does not wake itself. Message it directly:
channel broadcasts reach live peers only. `sminos:sminos` covers held
deliveries, expiry, channels and stopping threads.
