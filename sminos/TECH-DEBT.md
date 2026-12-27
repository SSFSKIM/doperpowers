# Tech debt

Known and left, one line each, with why. A line goes once it is mended.

## Session move: cargo and worktrees (`sminos_move_{wire,find,git,landing,cargo}.py`)

- A crash between writing down that a git setting is about to be set and setting it, with the same value set by hand before the move is taken back: that value is unset. Needs a crash and a coincidence in one step.
- After a crash in the middle of `place`, a write of the same size and with its time put back, to a file that was moved aside before the crash, is not noticed: its mark after the rename was not written down yet.
- A `--plugin-dir` that is a checkout existing at the destination gets the files it lacks there: they are untracked files, and nothing of its own is changed.
- A clone under a folder the far end may not read is said to be "not cloned there": `os.path.isdir` does not tell the two apart. The move is refused either way.
- One unreadable record in `$SMINOS_HOME/moves/known/` refuses every session's move from that machine, since it may be about any of them; the refusal names the file.
- A branch update is judged against all worktrees of the move, not only the one the branch belongs to: a second worktree of the same move, switched by hand to that very branch in the moments the session is put in place, would have its branch moved under it.
- A shallow clone at the destination is not asked whether it is the same project: it promises no history to compare. An unrelated shallow clone at the very same path would take the commits.
- A session's own folder that is a link at the source refuses the move, instead of being carried as a link and what it leads to.
