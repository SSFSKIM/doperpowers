# The person's messages that never arrived: what sminos publishes

What MAWS reads to tell the person that a reply of theirs did not reach its session (doperpowers#1050; the module
`sminos/skills/sminos/scripts/sminos_undelivered.py`). `sminos/tests/test_undelivered.py` holds sminos to it. A change
of shape raises `v`.

`$SMINOS_HOME/undelivered/undelivered.json` is rewritten whole (by rename) when a message is given up on. No file means
none was. `schema/undelivered.schema.json` is the shape, `examples/` one listing.

- An entry names a reply handed to the words door by `key`, its line's own, or a message `sminos send` recorded by
  `id`, which that command printed last. No message text, ever.
- Listed is only what is known not to have arrived. A hand-over nothing answered is not: it may have.
- An entry stays for the days a door's key is remembered (45), and the listing holds the newest 1000.
- `why` is a reason in sminos's words, meant for a detail; a surface words the outcome itself.
