# The inbox

Messages reach the human through the to-human view: the main session's,
through the message tool, and since `2026-12-12-subagent-messages-design.md`
a subagent's, relayed into the main view. Read in a long transcript, one is
easy to miss, and answering a subagent meant opening its transcript from the
agent strip. The human asked on 2026-12-12 for an inbox: every message unread
until they mark it read or reply to it, a count above the prompt beside the
open questions, and a reply to a subagent's message sent straight to it.

## What the human chose

Asked on 2026-12-12, four rulings:

- **What reads a message.** Every message starts unread. The person's own
  prompt, or `[ read ]` on a main-session message, reads every main-session
  message before it. A subagent's message stays unread until its own
  `[ read ]` or a reply to it. (Otherwise each turn's closing message, which
  the next prompt answers, would fill the count.)
- **Where a reply is typed.** In the prompt: `[ reply ]` turns it to the
  subagent, a line above it says so, Enter sends, Escape cancels.
- **A finished subagent.** The reply resumes it from its transcript, as
  SendMessage does.
- **Where the controls live.** On each unread message (`[ read ]`, and
  `[ reply ]` on a subagent's) and in the band: `N unread messages ·
  [ read all ] [ next ]`, on the ask's line, right of its buttons, while one
  is open (the owner's call, 2026-12-12). `[ next ]` brings each unread
  message into view in turn, and on an empty prompt, while a message is
  unread, Enter presses `[ read all ]` (except while replying to a subagent,
  where an empty Enter does nothing) and ctrl+L `[ next ]` (the owner asked
  for keys this simple and then swapped them, 2026-12-13). With text in the
  prompt, or nothing unread, both keys do what they always do (Enter sends,
  ctrl+L clears). A Cmd key would not do: it never reaches a plugin.

## The design

- **All in to-human** (`hooks/mods/inbox.tsx`, drawn by `to-human.tsx`).
  The band stacks one row per plugin, and a wrapper cannot reach into another
  plugin's row, so the view's `AbovePromptList` hook moves sminos' row to
  stand right above its own and places the count over the stack at the ask
  line's end, which it finds by the `[ answer ]` key (sminos' `ANSWER_KEY`);
  sminos' band itself is untouched.
- **Opt-in unread tracking (2026-12-13).** For short sessions the owner does
  not want to clear unread messages with Enter or carry the unread band. Unread
  tracking (`N unread messages`, `[ read ]`, `[ read all ]`, `[ next ]`,
  dim-on-read bullets, and empty-prompt `Enter` / `ctrl+L`) is therefore off by
  default (`ENABLE_INBOX_READS=0`; set `ENABLE_INBOX_READS=1` to enable by
  default) and can be toggled in-session with `/inbox [on|off|status]`
  (`immediate: true`, persisted across plugin reloads in `$.state` `inboxReads`
  and across `/resume` in `StoredInbox.reads`). Turning it on mid-session starts
  tracking from that point forward without retroactively flagging earlier
  messages; while off, ordinary message and reply activity writes no inbox
  file, while an explicit `/inbox on` or `/inbox off` persists that session
  preference. Subagent `[ reply ]` stays available on relayed messages even
  when unread tracking is off.
- **State** is the session's file under the configuration's `to-human/inbox/`
  (`StoredInbox` in `types/to-human.d.ts`), written as the folds file is and
  merged by id, so it survives a reload and a resume. A message sent before
  the file existed was never in it and draws as it always has; a headless
  session keeps none.
- **The reply** goes by `$.session.send` to the subagent's id, headed by
  `REPLY_LINE`: the engine hands a plugin's send to the subagent as its
  coordinator's words. The note each subagent gets at its start says a reply
  may come so headed. The main session's model sees neither the message nor
  the reply; a resumed subagent's new report reaches it as any report does.
- **The reply's record** is a `to-human.reply` row in the main conversation,
  a named `system` notice like `to-human.relayed`, drawn under the person's
  name and again on resume.
- **Taking the Enter.** Measured on 2.1.346: a `ui.key` hook can take Enter
  and empty the prompt cleanly, but the draft it reads holds a paste as its
  placeholder (`[Pasted text #1 +39 lines]`); a `prompt.submit` hook sees the
  paste expanded, but a drop leaves the engine's `Prompt dropped by a hook:
  <reason>` line in the transcript (redrawn on resume) and puts the draft back
  (a fill after it clears it). So a draft of typed text is taken at the key,
  and one holding a placeholder goes on to its submission and is dropped
  there. A draft holding an image is refused: a send carries text alone.

## Left out

- **The phone, the desk and MAWS.** Read state and replies live in the
  terminal's view; #852 carries the export of relayed messages, and now of
  replies and read state, to sminos' readers and MAWS.
- **Messages written as `<message>` spans**, which a session under the style
  writes only where the tool is missing: the inbox counts the tool's messages.
