# Orchestrating Teams

When long-horizon work outgrows one agent and its subagents, run it with
persistent peer threads (`SpawnThread`) in a shared channel: the lead holds
direction, cross-domain coherence, and settled updates to your human partner,
while peers own their areas.

## Patterns

- **Shared picture:** point each peer's opening brief at the living spec or
  roadmap and the part it owns, so peers optimize the root objective rather
  than their local slice.
- **Known parts:** give substantial children of a `doperpowers:decomposing`
  composite a thread each against its contracts and acceptance; retire finished
  tracks with `StopThread` (`mode: "retire"`).
- **Open route:** organize peers around engineering domains (outcomes and
  frontiers rather than directories or tickets), adding an independent research
  or measurement domain when the existing architecture itself is in question.

## `sminos` notes

- **Channel setup:** create a channel (`sminos channel create <name>`) and
  pass `channel` to `SpawnThread`. A session that is not a thread (e.g.
  MAWS-launched) cannot create one — reuse an existing channel, or have the
  first spawned peer create it, and coordinate from outside.
- **Shared memory lives in the repo:** messages reach only their recipients
  and there is no chat-log reader (`@log` is gone), so contracts, results, and
  findings other peers will need go in the spec or a linked ledger.
- **Waking:** a thread whose turn ended does not self-wake, and channel
  broadcasts reach live peers only — address a wakeable stopped thread
  directly with `MessageAgent`. See `sminos:sminos` for held deliveries,
  expiry, and stopping threads.
