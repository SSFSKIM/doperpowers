# Sessions MAWS released: what sminos publishes

What MAWS reads from sminos about a session it stopped to save memory and will run again (doperpowers#711; the
T2 design's Decision Log entry of 2026-12-04, `docs/doperpowers/specs/2026-11-17-sminos-channels-and-threads-design.md`;
the module `sminos/skills/sminos/scripts/sminos_release.py`). `sminos/tests/test_released.py` holds sminos to it.
A change of shape raises `v`.

## An app session outside a memory release

The machine’s endpoint writes `app-sessions.json` beside `rl10.json` by replacement. In
`{"version":1,"sessions":{"<engine session id>":{"app":"<app session id>","project":"<project id>","reason":"stop"}}}`
each engine and app occur at most once. `reason` describes a missing process, never whether one is alive:
`stop` (by its person), `fault` (its engine failed), or `ended` (including an unexplained loss). A live process
speaks for itself. An archived, deleted or replaced session leaves this file.

Only a current local lane B record counts. This is a membership statement, never ownership or access. A
member whose process is gone remains stopped. If the statement arrives after the local automatic
`retired` (`reason: ended`), sminos can join it again under its own record; a move, hand-off, explicit
retirement or different controller is not that end. A statement neither starts an engine nor asks MAWS to:
mail waits until the person resumes it. Only an actual memory release signals the automatic wake below,
and not after an explicit Stop. An older MAWS makes no statement; an older sminos ignores this file.

## The calls MAWS makes

| call | when | what it does |
|---|---|---|
| `sminos release <engine session id>` | before MAWS stops the session's process to save memory | marks the session's record; once the process ends, the session stays a member, `stopped`, instead of being retired |
| `sminos release <engine session id> --end` | when the person closes or archives the session in MAWS | ends the release: what is held for the session is settled (recorded, not delivered), and the session is retired as before |
| `sminos owed --lane --json` | on demand | prints the listing below, read afresh |

Both `release` forms refuse to run inside a Claude session (exit 1). `release` refuses a lane A session (exit 1):
sminos wakes it itself, so its process must keep running. It exits 4 for a session with no record here, or one whose
thread already ended: nothing of sminos addresses it. `release --end` on a session with no mark changes nothing
(exit 0); one that cannot settle what is held just now exits 1 and keeps the mark, so run it again. The mark ends on its
own once a process of the session started after it answers at its inbox (MAWS or a terminal's `claude --resume`):
until then the session stays held, so a message never reaches a process still starting up.

## The listing

`sminos owed --lane --json` prints it. The sminos daemon keeps the same document in `$SMINOS_HOME/released/held.json`,
rewritten whole (by rename) whenever it changes, at the daemon tick after a message is held. No file means nothing
is held. `schema/held.schema.json` is the shape; `examples/` has one listing with two entries and an empty one.

```json
{"v": 1, "held": [{"session": "<engine session id>", "project": "<project id>",
                   "key": "<writer>:<seq>", "kind": "say" | "send", "owed": "<the event's ts>"}]}
```

- One entry per held event. The entries are sorted by `owed`, then `session`, then `key`.
- `session` is the engine session id, the one MAWS's index carries.
- `key` names the event in its project's log (a reply's, below, names no log event). `kind` is `send` for a
  `sminos send`, `say` for any other message.
- `owed` is the event's own timestamp (UTC, with milliseconds); a reply's is when sminos recorded it.
- No message text, ever.
- MAWS starts the session; sminos's ordinary delivery then pushes each held event once. MAWS sends nothing itself.
- A reply the owner pressed on a surface that is no terminal (`sminos words act`, the hosted store's H6) is held in
  sminos's own store, not in a log, and is listed the same way: one entry per reply owed to a released session, `key`
  its own (`<machine>/press:<n>`, in no project's log), `kind` `say`, `owed` when sminos recorded it. Run the session
  for it as for any entry; sminos delivers it once the machine's endpoint has passed it. The shape is unchanged.

## What other readers see of a released session

- `sminos list --json` and `sminos who --thread <name>`: `"state": "stopped"` and `"released": true`. The field is
  absent on every other row (never `false`).
- The RL10 `member` frame: `lane: "B"`, `state: "stopped"`, no `launch`. No new key.
- A sender's line: `recorded and held (held:lane): MAWS stopped the session to save memory; it gets this once MAWS
  runs it again`. A plain `say` or `send` exits 0 on it; `say --exit-held` exits 3; `send --wait` exits 4 (a
  thread) or 2 (a session that is no thread, refused as before). A program tells the hold by the `held:lane` token.
- After 30 days released without `--end`, the sminos daemon ends the release itself (a backstop for a MAWS that is
  gone). There is no three-day end.
