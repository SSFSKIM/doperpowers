# Tech debt

Known and left, one line each, with why. A line goes once it is mended.

## Session move: cargo and worktrees (`sminos_move_{wire,find,git,landing,cargo}.py`)

- A crash between writing down that a git setting is about to be set and setting it, with the same value set by hand before the move is taken back: that value is unset. Needs a crash and a coincidence in one step.
- After a crash in the middle of `place`, a write of the same size and with its time put back, to a file that was moved aside before the crash, is not noticed: its mark after the rename was not written down yet.
- A `--plugin-dir` that is a checkout existing at the destination gets the files it lacks there: they are untracked files, and nothing of its own is changed.
- A clone under a folder the far end may not read is said to be "not cloned there": `os.path.isdir` does not tell the two apart. The move is refused either way.
- One unreadable record in `$SMINOS_HOME/moves/known/` refuses every session's move from that machine, since it may be about any of them; the refusal names the file.

## Session move: the mover (`sminos_move_worker.py`)

- What came is compared with what was sent before the session starts at the destination and at each start after that, not again while it is held there: a file of its worktree that somebody edits in those seconds (minutes, where the link stalls) is named to nobody. Left because the comparison reads whole worktrees, and the session looks at a file before it writes it. **Trigger:** seen once.
- A background process of the session that somebody else starts in the moment between a worker's note that it starts one and its death is taken for the move's own, and ended if the move is undone. Left because the engine gives a job nothing of the caller's to tell it by, and a process held back behind the gate holds no work. **Trigger:** the engine's `--bg` answering with the mark its supervisor keeps of the launch (`dispatch.nonce`).
- A move the hub refused is brought to it again only by a worker that reached the destination by ssh first, and with no ssh in either direction and the first `moved` withheld the destination does not hear of the commit. Left because it heals once ssh is back and the asker is told that it waits. **Trigger:** a machine that is reached by the hub alone.
- What somebody typed into the session at the destination, held there before the commit of a move that is then undone, goes with what is taken back there. Left because it takes a person at that machine in those seconds, and giving it to the session where it goes on needs a way for texts back over the link. **Trigger:** seen once.
