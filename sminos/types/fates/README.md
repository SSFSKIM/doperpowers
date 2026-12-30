# What became of a session's messages: what sminos publishes

What MAWS reads to say, under a message a session sent to one on another machine, how far it is known to have come (MAWS's
`docs/doperpowers/specs/2026-12-30-rw10-g7-message-fate-design.md`, X11, whose table says what each step means and
proves; the module `sminos/skills/sminos/scripts/sminos_fate.py`). `sminos/tests/test_fate.py` holds sminos to it. A
change of shape raises `v`.

`$SMINOS_HOME/fates/<session>.json` holds one sending session's messages to other machines: the newest 200 of the last
14 days, oldest first. It is rewritten whole (by rename) when one of them moves. No file means there is none.
`schema/fates.schema.json` is the shape, `examples/` one listing.

- `id` is the message's position, opaque; `ref` is what the tool that sent it answered with, and one ref may name
  several messages of a session (one for each audience it wrote to).
- `to` has one entry a recipient on another machine, `n` its place in the message's own list. One on the sender's own
  machine is left out: the tool's answer was all of it.
- A reader shows a `step` it does not know as `unknown`, and a `why` it does not know as the plain step.
- `machine` is there only beside what that machine said. Without it a recipient that was closed to the sender, one that
  is gone and one that never answered read alike, which is the point: a reader adds nothing that tells them apart.
- Only the sending session's owner may be shown it. That someone may read the conversation does not say that they may
  know what the recipient does.
- No message text, ever.
