# Task Board, B7 — files and HTML on a task: execution (2026-12-02)

> **Composite:** `docs/doperpowers/specs/2026-11-27-task-board-design.md`, child **B7**. **Parent pin:** `17353fadc` (the composite with R21 to R24 ruled, B7's section written, the writer's two rulings, that the file and frame parts are built for any surface and that a human's comment with a file needs no words, and B7's two reviews folded). The child's section in the composite ("### B7: …") is its spec; D1 to D5, D8 and D9 are its design, with D4's one door, D5's form, the frame's seal and the writer's ruling binding; X1 to X3 and X5 to X8 are the contracts it changes in place. This document carries the constraints, the decisions the composite left to this child, the asks to other holders, the interfaces and the milestones, and nothing of the design.
>
> **Written against:** this repository's `main` at `e8271cd2b` (sminos 1.73.0, the `task` plugin 0.5.1, the published set at version 6). MAWS `master` at `ed0b7a8a8`, where B2 and B3 are landed whole and B6's first landing is merged (MAWS #950); its facts below are as read there. B6's second landing is not merged, and this document's work in MAWS starts after it.
>
> **Read before M1:** the composite whole; B1's execution document `docs/doperpowers/plans/2026-11-27-task-board-b1.md`, "The store's steps" and §1, §3 and §5; B6's `docs/doperpowers/plans/2026-12-01-task-board-b6-times-reopen-sort.md`, §23 and §24, which this child extends; `sminos/types/tasks/README.md`; `sminos/tests/tasks-contract.gen.py`'s head; `docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`. **Before M2**, in MAWS: B2's execution document `docs/doperpowers/plans/2026-11-28-task-board-b2-local-page.md` (its Constraints, P10, P11, P14, P15, P21, "The look", §7 to §9, §12 to §14), B3's `docs/doperpowers/plans/2026-11-29-task-board-b3-maws-app.md` (its Constraints, §16 to §18, §22) and B6's document as it stands after its second landing; `src/shared/ipc/wire.ts`'s head; the file frames' document `docs/doperpowers/plans/2026-11-15-ux-wave-U6b-2-file-frames.md` (Interfaces §C and §D); `src/render/policies.ts`'s head.

After this child a task can show, and not only say. An agent that needs the owner to press a button in a console attaches a picture of the console and writes `![the console](console.png)` between two steps of the body; the card draws it there, and a press shows it at full size. A recording plays where it stands. A body that needs a table of colored states, a chart or a small interactive check writes it as HTML, and the card runs it in a frame of its own, in the board's colors, where it can use scripts and the network and can reach nothing of the owner's. The owner answers the same way: a screenshot pasted into a comment, a recording picked when marking a task done; the asker is told a file came, and reads it by its path.

Nothing in use today breaks on the way. The first milestone is sminos's and ships alone: a MAWS that has not caught up reads the newer sminos as it reads today's. The new MAWS over an older sminos draws the board as before this child, with no file and no attaching.

How to see each of these is Concrete Steps. What closes the child is its acceptance in the composite, cut into clauses under "The acceptance, by clause".

## Progress

- [x] (2026-12-02) This document written against the composite, then at `313f34353`, this repository's `main` at `e8271cd2b` and MAWS `master` at `ed0b7a8a8`, and self-reviewed.
- [x] (2026-12-02) The document's two independent reviews, of its design and of its milestones' buildability, each asking for changes: fourteen findings and a note of the question sheet's holder's, all taken, none dismissed. The design review found no way from the sealed frame to the page's credential or to the app's bridge, so scripts and the network stand. What moved: the sweep deletes against the written store, and with no store (Y7); a copy is published under the lock (Y6); a file is read by `sminos task file` beneath directory descriptors, and MAWS opens nothing of the store (Y19); files need the service's word as well as the door's version (Y23); an unanswered line with files waits and is never replayed to a door that refuses it (Y35); a human's comment with a file needs no words, by the composite's writer's ruling (Y13); one shared reading of a body, board-local (§35, §36); a block the board does not take keeps its Markdown (Y28); the set's file fixtures are replayed by name and byte (§29); a card's files are released with the card (Y31); the sealed lookup's producer and handoffs, in J6 (§34); M3's witness of the seal split in two; `e2e:deliverables` on B7a; M8 rewritten to produce A14's evidence. This wave is the review round: no further review follows.
- [x] (2026-12-02) The owner's ruling on a link inside a frame (the composite's R25): "Open in your browser (Recommended)". Y27, §31, §33, §34, §36, J6, Z.i and the link presses of M3, M4, M6 and M8 are written for it. And their word on starting this child: "Build it (Recommended)".
- [ ] The holders' answers to J1 to J8 ("What B7 asks"), each written under the table. J1 to J4 are answered before M2 starts; J5 to J7 before M4; J8 before M5.
  - [x] (2026-12-01) J1 to J4, the question sheet's holder: J3 and J4 yes as written, J1 and J2 yes on conditions, folded ("The answers" under the table, §33, §36, M3, M6).
  - [x] (2026-12-01) J5 to J8, ux-wave (the holder the architect named): J5, J7 and J8 yes as written; J6 yes on three conditions, folded ("The answers", Y26, Y27, Y31, §34, §36, M4, M6, M8; the composite's R24 and D9).
- [x] (2026-12-02) M1 — sminos and `task`: the files beside the store, `--attach`, staging, a line's files, the readers, the notice's third form, what agents are told; the set at version 7. sminos 1.74.0, `task` 0.6.0; task review clean after one fix round (staging's exits, a damaged copy replaced, the third form's count captured, the older-writer proof run on the set-6 code, §31's frame sentence true of both surfaces). Merged as #707 (merge `d22acd5c4`), released: sminos 1.74.0 and `task` 0.6.0 on both Macs, the daemons restarted on the new code, `task list --json` at set 7; the set's digest `9e6a64367787a3c22b38dba14cb5843742329e0133e6bf9fae2bcac2686ad419` (54 cases), which M2 pins from the merge commit.
- [x] (2026-12-03) M2 — MAWS: the pin at version 7, the model, the service's file read and staging, the wire. Branch `task-board-b7` at `316e52b95`: hosted gates green (run 47162738514, cross-build among them), the mini's `e2e:lane-a` (57) and `e2e:supervisor-daemon` (30) green. Task review in three rounds: held copies bounded while they fill, one admission path for uploads, writes whole and a failed append refused at commit, disjoint success shapes, and a read that waited past its caller's bound starts nothing; three limits recorded for B7a's pull request (an evicted copy's bytes freed before its close, the tolerant codec's strip of a malformed reply, and one process past its caller for a read admitted at the edge of its bound).
- [x] (2026-12-04) M3 — MAWS: the page server: the board's file routes, and the frame host. At `f45bafa57`: hosted gates green (run 47238030500); the mini's Chrome 158 and Safari 27 check green (the frame loads from `sealed-frame.localhost` opaque, its last height 160 in both, a press gives the parent a live activation, K42 not needed); a `VIDEO_MAX` staging 0.5 to 0.7 s. Task review in three rounds: a ticket renews no pairing and dies with it, stop is terminal for the tickets, the body reader lets go of its chunks (shared with the sheet, the holder's yes), the form and the press-outside witnesses made to prove what they claim, the pairing left the holder's; a ticket opened alone keeps its opacity and subresource policy but not its navigation (D9's limit, the composite's writer's word).
- [x] (2026-12-04) M4 — MAWS: main: a token for a sealed frame, its network, media from memory. Branch `task-board-b7` at `a9c7beecf`: hosted Linux `static,unit,probes` green (run 47297326838, the same tree), `e2e:lane-a`, `e2e:supervisor-daemon` and `e2e:deliverables` on GitHub's hosted Macs green (run 47382699647); the mini at `42d3085ff` found the sealed frame in a process of its own and a press crossing to it. Task review in three rounds: sealed requests judged first, a capped ancestry walk unknown, no encoding of an oversized document, the unknown-frame cancel logged, and the WebTransport witness made exact. WebTransport to a local address stays open, the owner's known limit (J6), after three tries that each still sent 6 datagrams.
- [ ] Landing B7a (M2 to M4).
- [x] (2026-12-04) M5 — MAWS: files drawn: placed, in rows, at full size, playing. Branch `task-board-b7b` at `e7ed21a13`, cut from M4's `d11b4bc59` and rebased onto B7a once it lands: hosted gates green (run 47303849476), `e2e:lane-a` on GitHub's hosted Macs (the route ruled for per-milestone runs) 61/62, M5's case green and the one red M4's WebTransport witness (run 47346298379). Task review in two rounds: a card's files held to a read of the live connection, a picture inside a link drawn after it, an app read ended on leaving, a file replaced under its name started fresh, an undecodable picture drawn K34, and Escape from full size's close. One minor carried to M6 (§35's As built).
- [x] (2026-12-04) M6 — MAWS: HTML drawn: frames, and tags in a sentence. Branch `task-board-b7b` at `8262c922b`: hosted gates green (run 47406970215, the hand-edited lockfile accepted by the frozen install), `e2e:lane-a` on GitHub's hosted Macs 63/64, both M6 cases green and the one red M4's WebTransport witness (run 47406938428). Task review in two rounds: the frame address refused at the component and checked at the page, each try its own iframe with the mint bounded, a given-back block's references resolved, an unplaceable file kept in the row, the parser declared, lane-a's font and height. Recorded: the one-way reference scope (§36's As built) and lane-a's height poll starting at observation.
- [ ] M7 — MAWS: the human attaches.
- [ ] M8 — MAWS: the pictures, the owner's look, the real door; the acceptance.
- [ ] Landing B7b (M5 to M8).

## Words this document adds

The composite's Terms (file, placed, frame, staging among them), B1's words, B2's, B3's and B6's keep their meaning here. Added:

- **Kind**: which of the seven things a file is, read from its bytes (§29).
- **A file's record**: what a task, a comment or an outcome holds of a file: its id, the name it was attached under, its kind and its size.
- **The seal**: what makes a frame hold nothing: its document is of an opaque origin (an origin equal to no other, its own address's included), which the policy served with it makes; it is served from a host that is not its surface's; and nothing of an agent's HTML reaches any other document.
- **The frame host**: the second host name the page server answers, where frames and nothing else are served. **A ticket**: the unguessable last part of one frame's address there.
- **A sealed token**: a token of main's file frames issued for a frame's document, as against one issued for a file a session's path names.
- **An upload**: bytes a surface is handing the board's service piece by piece, before they are staged.
- **An older sminos**: here, one whose readers give no `set`, or one under 7. **A daemon of before this child**: a `mawsd` built before B7a, which a newer app can be connected to (Y23).
- **The neutral parts**: the four things the composite's writer ruled are built for any surface (the file component, the frame component, the frame host, the sealed token), with their shared modules.
- **CI-opt**, **the architect**: as B6's document names them.

Interface sections are §29 to §37, on from B6's §23 to §28. Decisions are Y1 to Y35. The asks to other holders are J1 to J8. The look's settlements go on from B6's K28 as K29 to K41. `S/` is `sminos/skills/sminos/scripts/`, `T/` is `sminos/tests/`, and in MAWS `R/` is `src/renderer/src/`.

## Verification

- This document: one independent read of its design and one of its milestones' buildability by `doperpowers:adversarial-reviewer`, routed by the composite's writer; both ran on 2026-12-02 and are folded (Progress). It is reviewed no further: the milestones' task reviews take it from here.
- Each milestone: the task review of doperpowers:subagent-driven-execution at its boundary. M1 (the set every later milestone pins), M2 (the model and the service M3 to M7 read) and the neutral parts' interfaces in M5 and M6 are reviewed before anything consumes them.
- The branches, through doperpowers:review-code: M1's pull request at **medium**; landing B7a at **high**; landing B7b at **high**. M1 decides nothing of whether or to whom anything is sent and starts no process; two things raise it to high, as in B6: a diff that touches the sending in `S/sminos_tasks.py` beyond the one composer (`send`, `_notice`'s table, `told_of`), and a sweep that can remove a file a kept task names (its test is the guard; a reviewer who cannot see that test hold raises the rung). B7a puts routes on the page server, a door into every session on the machine, and a new kind of frame with the network in main; B7b is the code that keeps an agent's HTML out of the board's own document. A mistake in either hands a script the owner's powers.
- *As run for M1* (2026-12-02): the task review was the medium rung's reviewer over M1's whole diff, then over its fix; the branch review would have read the same diff at the same rung, so the task review stands for it.
- A file of another holder's that a landing touches, that holder reads before it is handed over (J1 to J8).
- No gate calls a model, and no paid run is planned. What is therefore not seen before the child closes: a third-form notice in a real asker's conversation (its text is M1's tests' and the set's fixtures'; A14 asks for the outcome's mark, which a rig can read, since a notice that is sent wakes a session), and whether an agent given the words places a file well (the words describe an interface and ship on review, Y17). Either can be witnessed later for two short turns of a model, with the owner's yes and a cap; neither blocks.
- The look: the owner's eye, on pictures of the built board at M8. No review by an agent stands in for it.

## How it lands

Three pull requests.

| landing | where | holds | waits on | what a user has after it |
|---|---|---|---|---|
| M1 | this repository, a worktree's branch from `main` | M1 | nothing; B6's unlanded work in MAWS does not hold it | from a terminal and for every agent: `--attach`, files in `sminos task show` with their paths, `sminos task done --attach`, the third-form notice; a MAWS not yet caught up draws the board as it did |
| B7a | MAWS, branch `task-board-b7` | M2, M3, M4 | M1 merged and released (the pin is cut from its merge commit); B6 landed whole; J1 to J7 answered | nothing new on screen: the board reads a sminos of either side of version 7, the service reads and stages files, the page server and main can serve a sealed frame |
| B7b | MAWS, the same branch | M5 to M8 | B7a; J8 answered; the owner's look at the pictures | files and frames on the card, and attaching |

In this repository: the pull request raises the sminos plugin's version and the `task` plugin's (`scripts/bump-version.sh --plugin sminos <new>`, `--plugin task <new>`, each checked with `--since origin/main`), in the commit that changes each; `ci-gate` is green on its head, its body ends with the session line, and it merges when its review is clean. In MAWS, each landing follows B6's steps ("How it lands" there): its gates green on its head, its branch review clean, one line to the architect, and the architect merges. Where master moved under the branch, the branch takes master and the gates run again. The collisions known: the wire's minor (Y22), `src/endpoint/by-effect.ts` (J4's two rows), `src/mawsd/sheet-page/checks.ts` and `headers.ts` (J1 to J3, which the sheet's holder's own branches also edit), `src/main/app.ts` (one argument, J6), and `src/main/csp.ts`.

## Constraints on every milestone

**Binding inheritance** (the composite).

- **One door** (D4, X2). A human's act with files is a line handed to `sminos task act`. Staging is a command of sminos's, `sminos task stage`. Reading a file's bytes is one too, `sminos task file`. Nothing in MAWS opens anything under the sminos home's `tasks/`, to write or to read (Y19).
- **The notice's form** (D5, X6) is the set's grammar's, composed by one function. MAWS writes no text to any session and parses none.
- **The seal** (D8, D9). No script an agent wrote runs in a document that holds a power of its surface: an HTML block reaches a document only as a frame's, served under the frame's policy, from a host that is not the surface's own. No file's bytes are served at an address a credential does not guard.
- **An `iframe` given its document by `srcdoc`, by a `blob:` or by a `data:` address inherits its parent's content policy and, without a sandbox, its origin.** A frame is therefore always an address with a response of its own. This is why the app's frame goes through main and the page's through the page server.
- **The neutral parts** (the writer's ruling, the composite's "Since the approval"; X8). The file component, the frame component, the frame host and the sealed token, with their shared modules, live outside `R/task-board/`, `R/task-board-app/`, `src/shared/task-board/`, `src/services/task-board/` and outside the sheet's three directories; they import nothing of the board and name nothing after it; what each needs of a surface it takes through a host interface of its own (§35, §36), which `TaskBoardHost` supplies and the question sheet's host can supply too.
- **The store's rules** stand as B1's document states them: the lock is a leaf, only the command writes, a writer keeps every field it does not know, and the store's own `version` stays 1.
- **The published set** is written by its generator by hand from this document's shapes, never by the commands; MAWS pins it by digest from its merge commit and never edits the copy.

**This repository's rules** (M1): those B6's document lists under the same heading (Python 3.9 and the standard library only, `fullmatch`, nothing of the question sheet's touched, the repository public, version bumps by the script, gates through `ci-gate`), and the root `CLAUDE.md`'s "Changing agent-facing text" for §31.

**MAWS's rules** (M2 to M8): those B6's document lists under the same heading, word for word: nothing of MAWS is built or run on the owner's MacBook; the hosted gates and CI-opt's Electron groups; landing through the architect; the six directories of another holder (`R/sheet/`, `src/services/sheet/`, `src/shared/sheet/`, `src/endpoint/`, `src/engine-host/`, `src/services/sessions/`), from which B7 imports as they stand and in which it edits only what a J row grants; the page server and the page as their holder's, with `apps/sheet-page/src/board/` and the board's own specs and rigs B2's and so B7's to change; both repositories public, pictures kept outside both; tokens only, copy in `copy.ts`, dates by `@shared/app/date-format`. Added by this child: `R/task-board/**`'s ESLint block (B2's) gains the two neutral directories; and an edit under `src/mawsd/sheet-page/` or `src/endpoint/` is built only after its J row is answered yes.

**Facts of the code**, each read at the pins above.

- **A line's fields are a closed list for each act** (`LINE_FIELDS`, `check_line` in `S/sminos_tasks.py`): a line with a field its act does not list refuses the whole call, exit 2, nothing applied. `text` is the only content a line carries, at most `TEXT_MAX` (10,000); a body is at most `BODY_MAX` (20,000).
- **The door keeps every first verdict by its key with the line's digest**, a refusal among them (`too-many-open` is the precedent for a `refused` that is kept).
- **Every writer changes a task in place** (`t.update(fields)`, appends), so a member an older sminos does not know, on a task, a comment or an outcome, survives its revise, its comment and its door.
- **A task is removed only by `hourly()`**, in one step under the lock: closed more than 30 days and `_settled`. `hourly()` runs in the daemon, at the installed plugin's version.
- **The notice has one composer**, `notice_text(clause, task_id, outcome, agent=None)`: the second form only for an outcome whose `form` is exactly the integer 2, the first for any other value, a newer door's among them. The door writes `form` in `_act`.
- **A reader hands on what the store holds** (`reader_task` starts from `dict(t)`), and gives `set`, 6 today (`SET`).
- **`task` hands the human's board's verbs to sminos with their arguments as given**, in the caller's directory (`task/cli/human.py`), so a flag of sminos's is a flag of `task`'s with no code. Its help is `task/cli/human_help.txt`, shipped as B5 passed it; `human.py`'s docstring holds it to this: a session that cuts `task --help` at its first 30 lines still reads the human's board whole. It is 16 lines today.
- **The question sheet copies an agent's referenced files into its record by their SHA-256** (`S/sminos_sheet_step.py`, `reference`), and MAWS reads them with `readBody` (`src/services/sheet/files.ts`): the record's directory and the one entered checked with `lstat`, the body opened with `O_NOFOLLOW`, a regular file, at most 16 MiB, an image handed on only when its bytes carry its type's signature (`imageTypeOf`). B7 uses none of that code: its own read of a file goes through sminos (Y19), and it checks the signature again as that code does.
- **MAWS parses what it reads openly** (`z.object`, `src/shared/task-board/model.ts`): a field the model does not know is dropped. So a daemon of before this child, over a version 7 sminos, hands a newer app the reader's `set` 7 with every `files` dropped, and its `readLine` refuses a line that carries the member. A field it knows must be of its type: `CommentSchema`'s `text` is 1 to 10,000 code points, so a comment with no text makes a build already installed unable to read the board.
- **The board's Markdown is the transcript's** (`R/task-board/TaskMarkdown.tsx` over `R/transcript/view/markdown/Markdown.tsx`). `remarkLiteralHtml` switches CommonMark's two HTML constructs off in the parser, so a tag is text today. `remarkTranscriptSources` turns any `html` node into its literal text and any image that is not inline data into a chip. After those come the sanitizer, `rehype-harden` and the URL gate, which pass an image's `src` only as `data:image/…`. `Markdown` takes a `link` component and a `decorate` pair (a remark stage first, and a trusted rehype stage after the gates); `R/owner/to-human/message-ink.ts` is the one user of `decorate`, and reads source positions, never decoded text.
- **A comment and a closing's words are drawn as plain text** (`TaskCard.tsx`, `whitespace-pre-wrap`).
- **The page's requests carry a Bearer credential and never a cookie** (`src/mawsd/sheet-page/checks.ts`, `bearerOf`), so an `<img>`, a `<video>` or an `<iframe>` cannot authenticate by its address. The checks run in a fixed order: the count of headers, the Host (exactly `sheet.localhost:<port>`), the route, the Origin, the credential. Every response carries `STANDING_HEADERS` (`headers.ts`): a policy of `default-src 'none'` with `img-src 'self' data: blob:`, no `frame-src` and no `media-src`, and `frame-ancestors 'none'` with `X-Frame-Options: DENY`.
- **The board's page routes answer JSON alone** (B2's P15, `board-routes.ts`), and **nothing of the board is stored in the browser** (B2's P11): a pending line lives in the tab.
- **The app's policy** (`src/main/csp.ts`): `img-src 'self' data: blob: maws-artifact:`, `frame-src 'self' maws-artifact:`, `media-src 'self' maws-artifact:`; no inline script.
- **Main's file frames** (`src/main/file-frames/`) issue a token to one page for one file a session's path names, served at `maws-artifact://<token>/<name>` by a responder that reads a `ByteSource`, with the type and the policy fixed at issue; at most 32 tokens a page (`FRAME_TOKENS_MAX`); released by the page, at its end and at quit. The policy they serve with, `STORE_FRAME_CSP`, is `sandbox allow-scripts` with no network source.
- **Main's frame policies cancel every network request from beneath a store frame** (`src/render/policies.ts`, `shouldCancelRequest`, `ALLOWED_BENEATH`): a `maws-artifact:` frame and every frame beneath it reaches only its own artifact, the PDF viewer and `chrome://resources/`. Navigations of a store frame, its downloads and its permission requests are refused, and the window opens no window (`setWindowOpenHandler` denies).
- **`layout.*` commands are main to renderer and outside the wire's manifest**; a `taskBoard.*` command is registered in the eight places B3's document lists, with a `NO_RULE` row in `src/endpoint/by-effect.ts`.
- **The board's service** (`src/services/task-board/service.ts`) runs the located `sminos` with `runBoard` (`cli.ts`), whose input is a string and whose output is bounded at 32 MiB; it is given the sminos home (`deps.home`).
- **The hosted browser gate's Chromium is Playwright's**, which is built without H.264; Electron's plays it. The executor confirms this on the first run that plays a video and corrects M5's fixtures if it is otherwise.

## What B7 asks, and of whom

Each row is an edit in a tree B7 does not hold. None is built before its holder says yes; a no, or a yes in another form, comes back to the composite's writer as a `BLOCKED` naming the row, and is never narrowed in silence. Who answers J5 to J7 is whoever the architect names as the holder of main's file frames, frame policies and content policy.

| | holder | where | what is asked | why | before |
|---|---|---|---|---|---|
| J1 | the question sheet's (the page server) | `src/mawsd/sheet-page/checks.ts`, `handler.ts`; `board-routes.ts` (B2's own) | two data routes of the board's: `GET /api/tasks/files/<id>` (the credential; another's Origin refused) and `POST /api/tasks/files` (the credential; the page's Origin; `paired()` asked again before the service; a body of bytes up to 64 MiB). B2's P15, "the board has no body route", ends | the board's files reach the page as data under its credential (Y18) | M3 |
| J2 | the same | `checks.ts` (`hostPasses`, `routeOf`), `handler.ts`, a new `frames.ts` | the frame host: a second Host the listener answers, `sealed-frame.localhost:<port>`, which serves one route, `GET /<ticket>`, with the frame's headers (§33) and none of the standing ones that forbid framing; and `POST /api/frames` on the page's host (the credential; the page's Origin), which mints a ticket for the document the page hands. Named for what it is and served whenever the page server listens, the board on or off: it is the sheet's to use too (the writer's ruling) | a frame needs an address and a policy of its own, off the page's origin (Y25) | M3 |
| J3 | the same | `headers.ts` | the page's policy gains `frame-src http://sealed-frame.localhost:<port>` and `media-src blob:` | the page frames only that host, and plays a video from memory | M3 |
| J4 | the question sheet's (the endpoint table) | `src/endpoint/by-effect.ts`; `test/endpoint/by-effect.test.ts` | two `NO_RULE` rows, `taskBoard.file` and `taskBoard.stage`, in B3's block, and the test's list | a wire command graded by effect needs its row; a remote caller stays refused until B4 | M2 |
| J5 | main's file frames | `src/main/file-frames/index.ts`, `tokens.ts`, `source.ts`; `src/shared/ipc/schema/layout.ts` | a sealed token: `layout.sealedFrame({ document })` answers `{ token, url }` for a document the asking page hands (at most 256 KiB), served from memory at `maws-artifact://<token>/frame.html` as `text/html; charset=utf-8` under `SEALED_FRAME_POLICY`, owned and released as any token | the app's frame needs an address main answers (the `srcdoc` constraint) | M4 |
| J6 | main's frame policies, and main's composition | `src/render/policies.ts`; `src/render/store-serving.ts` (one more name, on the architect's word); `src/main/artifacts/index.ts` (`installStorePolicies`) and `src/main/app.ts`, through which the tokens' `sealedOf` reaches the request filter as `ownerOf` does today; `src/main/window.ts`, whose window-open handler opens a web address in the default browser and still makes no window | a request from beneath a sealed token's frame, and beneath no other store frame, passes when its address is `http:`, `https:`, `ws:` or `wss:`. Every other rule stands: navigations, downloads, permissions and WebRTC stay refused for it, and no window is made; a web address a frame asks a window for is opened in the default browser instead (Y27) | the owner asked for the network in a frame (R24) and for its links to open in the browser (R25); today main cancels the first and denies the second | M4 |
| J7 | main's content policy | `src/main/csp.ts` | `media-src` gains `blob:` | the app plays a video from memory (Y18) | M4 |
| J8 | the transcript's Markdown (the architect names its holder, if it has one) | `R/transcript/view/markdown/Markdown.tsx`, `sanitize.ts` | two optional props on `Markdown`, neither changing a caller that passes none: `image`, a component that draws every image in place of `TranscriptImage`, as `link` does for links; and `html: 'constructs'`, with which the parser keeps CommonMark's two HTML constructs. A caller that passes neither keeps today's parser, and the transcript's suite passes with no edit, `sanitize.test.tsx`'s case of a tag alone on a line among it; what the board does with the constructs on is the board's stage's (Y28) | the board must see an HTML block and an image where they stand in the tree (Y8, Y28) | M5 |

**The answers.**

- **J4** (2026-12-01): yes, as written.
- **J3** (2026-12-01): yes. The holder asked that `img-src` gain `blob:` if the board draws pictures from object URLs; the page's standing policy already holds `img-src 'self' data: blob:` (read on MAWS `master` at `b367a7f7e`), so J3 stays the two sources it asked.
- **J1** (2026-12-01): yes, on three conditions, each now part of §33 and M3's proofs. (a) The `Content-Type` of a file route is only a kind among §29's seven, never from the name or the request, and nothing else is served: the service's kind is read from the held bytes (Y19), and bytes of no kind are `gone`, 404. (b) A `POST /api/tasks/files` past `VIDEO_MAX` is refused by its `Content-Length` before a byte of the body is read, and, with no length, by counting as it is read; one staging body is read at a time for a credential, and a second while one is read is answered 429 `{"why":"busy"}`, so the daemon never holds several 64 MiB bodies. (c) The page server's own deadlines (the sheet's C4, the slow reader) stand; the holder's later word: the 30 s `requestTimeout` is far above a 64 MiB loopback stage, so nothing per route is built, and a measured stage time near it comes back to them first. Advised, and taken where cheap: a large file route answer is written from the service's held copy in pages, not built whole in memory.
- **J2** (2026-12-01): yes, on three conditions. (a) The frame's own policy carries `sandbox` with `allow-scripts` (R25's two popup tokens, as asked then, went with the later ruling that a frame opens no window), never `allow-same-origin`, so the document is opaque opened alone too: `SEALED_FRAME_POLICY` (§33) and M3's "in a browser, alone". (b) M3 shows `sealed-frame.localhost` resolving and loading from the page in Chrome and in Safari on macOS (the page listens on `127.0.0.1` and `::1`; the browser resolves `*.localhost` itself); a frame that never loads is drawn as its text (K37), never by `srcdoc`, a `blob:` or a `data:` address (§36). (c) `POST /api/frames` is not gated on the board, since C9 mints its previews through it; the 64 tickets a credential are shared by the board and the sheet, so the frame component mints a ticket at every mount and every new document, and mints once more where a frame has not reported (a ticket dropped as the oldest answers 404, with no script), never drawing an empty frame (§36).
- **J5 to J8**: ux-wave holds main's file frames, the store policies and `window.ts`, `csp.ts` and the transcript's Markdown (the architect's word). The architect asks that B7 and C9 share one sealed frame, one policy and one Markdown `html` mode, which the neutral parts are.
- **J5** (2026-12-01): yes, as written. **J7**: yes. **J8**: yes, as written; with neither prop the parser is today's and the transcript's suite passes unedited. ux-wave notes that `INLINE_STYLE`'s five properties take no `url()`, so a tag in a sentence makes no request.
- **J6** (2026-12-01): yes on three conditions; ux-wave is content with the handler that denies and then opens, and reads M4's and M6's diffs that touch its files at their review.
  1. **The public network only, from beneath a sealed frame.** `shouldCancelRequest` also cancels, judged on the request's address as it is asked (its host as written, never a resolution of it), a request whose host is loopback (`127.0.0.0/8`, `::1`, `localhost` and any name under `.localhost`), private (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7`), link-local (`169.254.0.0/16`, `fe80::/10`), the shared space and the tailnet (`100.64.0.0/10`), or a name under `.local`, `.internal`, `.lan`, `.home.arpa` or `.ts.net`; an IPv4 address written in an IPv6 form (`::ffff:a.b.c.d`) is judged as its IPv4. The reason (ux-wave's): another member's agent can write a task's HTML that then runs on this Mac, and a simple request needs no preflight, so a frame could reach local development servers, model endpoints and tailnet machines and read any answer sent with `Access-Control-Allow-Origin: *`. A name that resolves to such an address (DNS rebinding) is not caught, and is a row in MAWS's `docs/tech-debt-tracker.md` written at M4. **The owner ruled on it (2026-12-02): "공개 인터넷만", the public internet only**, over loopback for a frame whose document was written on this machine and over R24 unrestricted; that alternative is closed. It narrows R24, and reached the owner through ux-wave. The page cannot express the same rule (below).
  - **How far the page follows the ruling.** On the page the frame runs in the owner's browser, and nothing there filters by address: a content policy can allow sources but refuse no address range, and the browser's local network gating (Chrome's Local Network Access) does not apply to a document served from loopback, which `sealed-frame.localhost` is, whose requests to loopback and the private ranges are not local network requests in its terms (the WICG explainer, "`loopback` -> anything"; Safari has none). What a policy can do is limit the schemes. **The owner ruled (2026-12-02): https only on the page**, of three put to them (https only; no network on the page; left open as a limit). The frame's policy lets it load and fetch over `https:` and `wss:` alone, with `data:`, `blob:` and inline script as the frame needs: a library from a CDN works, and every plain `http:` and `ws:` request is refused before it is sent (the page server's own host, a loopback development server, a device on the network, a tailnet machine served over `http`). Public `http:` is refused too. **What remains, a limit the composite's D9 states**: an `https:` or `wss:` request to a local name or address whose certificate the browser trusts (a tailnet machine under `*.ts.net` through `tailscale serve`, a development server with a locally trusted certificate). DNS rebinding is mostly closed by it, since a rebound name meets a certificate not its own.
  - **The app's frames carry the same policy**, on top of main's address filter: `SEALED_FRAME_POLICY` stays one constant for both surfaces. One block then behaves alike on both (a `http:` library that loads on one and not the other would be a fault an agent cannot see from the body), the architect asked that B7 and C9 share one policy, and in the app the policy refuses a plain `http:` request in the renderer before main's filter is asked, which leaves the filter one rule fewer to be right about.
  - **A frame opens no window; its parent opens a pressed link** (the composite's writer's ruling, 2026-12-02, as following from the owner's R25 and their public-internet ruling). A window a frame's own script opened would be a navigation of a new tab, which no frame policy governs and nothing on the page filters. So the frame has no `allow-popups`: its link script posts `{ sealedFrame: n, open: <address> }` to its parent, and the parent opens it only where it is `http:` or `https:`, `isLocalAddress` does not call it local, and the press's user activation is still live (Y27). A script's unasked post opens nothing. The writer ruled it for the page; it is built on both surfaces, since one `SEALED_FRAME_POLICY` cannot both carry `allow-popups` for the app and not for the page, and the parent's check is stronger in the app as well: an opening there now needs a press, where the window-open handler alone could not tell one. So `src/main/window.ts` is not edited, and J6's second condition (the bound on openings) has nothing left to bound. A link to a local address inside a block opens nothing on either surface; an agent that wants such a link writes it in the body's Markdown, outside the block, where the board draws it with its host (the composite's D9). Safari: whether a press inside a frame leaves its parent a live activation is unverified, and M3's real-Safari check tests it; if it does not, Safari alone gets K42 (the address and an Open button in the board's own interface), and nothing opens unasked.
  - **One predicate, one table** (ux-wave's condition, 2026-12-01): `isLocalAddress` is one function, B7's, in `src/shared/sealed-frame/local-address.ts`, used by main's request filter and by the frame component's opening check; both callers are tested against one exported table of cases, so a fetch and an open refuse the same set. A refused open is silent.
  - **The frame's messages** (the question sheet's holder's three checks, 2026-12-01): the parent acts on a message only when its `source` is that frame's own `contentWindow` (an opaque origin posts as `'null'`, so the origin tells no two frames apart); it takes the two shapes alone, the height report and the opening, and drops anything else silently; it parses the address with `URL` and opens only that object's `href`, `http:` or `https:`, not local, with no opener and no referrer.
  - **The witnesses** fetch the rig's server over `https`, under a name the rig maps to it, with a certificate the test browser is told to accept (Playwright's `ignoreHTTPSErrors`; in the app's e2e harness a certificate the harness trusts, never a switch that ignores certificate errors in the built app), and show a plain `http:` fetch refused by the policy.
  - **WebTransport, a known limit** (the M4 review, 2026-12-04; the Task Board design holder's ruling, to the composite's D9; the owner, 2026-12-04: "Accept as known limit (Recommended)"): in the app every request path of a sealed frame but WebTransport is held to the public internet. WebTransport is not. Chromium sends it to the network without Electron's request filter, so `isLocalAddress` does not judge it, and three facts of Chromium 152 leave it open (the runs below): no switch removes the API; its local network check does not treat a `maws-artifact:` document as public, so it never asks (main's permission handlers already deny a store frame every permission, and nothing was asked); and `--disable-quic` does not reach it. The runs: at `d11b4bc59` with QUIC on (run 47284463562) and at `23fe4da21` with `--disable-quic` (run 47290015546), a sealed frame's session to a UDP socket on 127.0.0.1 sent 6 datagrams each time, against a control that reached its socket; and at `0912804e5` (run 47301995325), with the document served `treat-as-public-address` and the app's session denying `local-network-access`, `local-network` and `loopback-network`, the frame and a `srcdoc` frame inside it each sent 6 (both controls arrived), so that try came out too (`a9c7beecf`, the tree of `59e1ea51e`), by the owner's ruling "Accept as known limit". The switch is reverted (it cost HTTP/3 and stopped nothing); no in-frame guard (an `about:blank` or `srcdoc` frame has a fresh global, which `frame-src` does not govern) and no `connect-src` list (it would undo the owner's public-internet ruling). Lane-a's in-app network case keeps the probe as a witness that does not fail on the frame's packets, its annotation carrying the API, the outcome and both counts, so a later Chromium that refuses it shows there.
  - **Two more paths, measured at B7a's landing** (the branch review and ux-wave's read, 2026-12-04; the owner asked whether to accept both as known limits, which gates B7a's pull request). *A public name that points at this machine*: every check judges the address as written, never what its name resolves to, so with `probe.example` mapped to 127.0.0.1 a sealed frame's https fetch got a 200 and its wss reached the listener, 2 connections accepted, and the same with ux-wave's try (`treat-as-public-address` and the local-network denials; measurement commit `042ab1a21`, never on the branch; runs 47388255115, 47388290924), so the try stays out and lane-a keeps the case as a witness. *TURN over TCP*: WebRTC is governed by neither CSP nor main's filter, and `disable_non_proxied_udp` stops UDP alone; the tracker's E2 row (every deliverable frame and the file viewer's HTML frame already) now covers the sealed frame, closed by its route (a dead session proxy with the policy) for all frames at once. Both are lines of the known-limits comment by `SEALED_FRAME_POLICY`, beside WebTransport. Main's filter now passes a sealed frame `https:` and `wss:` alone, as its policy does.
  2. **An opening is bounded.** The window-open handler opens a web address in the default browser only while a window of MAWS's is focused, and at most once a second and three times in any ten seconds; an opening past the bound is dropped. Main cannot tell a press from a script's call (the composite's D9), so the bound is set where a person's pressing never meets it and a script cannot flood the browser. D9's limit reads "unasked, but bounded". (Superseded the same day: a frame opens no window, and its parent opens a link only on a live press; see the ruling below, so this bound is not built.)
  3. **A sealed frame costs nothing off screen.** A frame whose place is off screen is unmounted, its token or ticket released, and made again (a new mint) when its place returns, the rule MAWS #951's work set for what is off screen. M4's first step witnesses that a sealed frame runs outside the app's renderer process: a busy loop in a sealed frame leaves the app's own interface answering. If the frame shares the app's renderer process, the executor stops before building past that step and reports, for the composite's writer and ux-wave to decide together.

Not asked: nothing of `src/services/sheet/files.ts` is imported or moved. The board's service asks sminos for a file's bytes (Y19) and reads their kind with the neutral kinds' table (§32); what the sheet's own reader does for video is the sheet's holder's.

**Where an answer is no.** J2 with no second host: a frame cannot be served off the page's origin, and the page draws an HTML block as its text until the composite's writer and the owner decide otherwise. J6: a frame in the app runs scripts with no network, or its links open nothing there, either of which is less than the owner ruled (R24, R25) and theirs to accept. J1 or J4: no file on that surface. J5: no frame in the app. J3's `frame-src`: the page cannot frame the frame host whatever J2 granted, and draws every block as its text, as under a no to J2. J7 or J3's `media-src`: a video is offered by its name and is not played. J8: the executor stops; splitting the body's source at its HTML blocks outside the Markdown tree was weighed and breaks a list that holds a picture.

## Decisions settled at authoring

Each is a choice the composite left to this child. Shapes and constants are in §29 to §37.

**Files in the store** (M1).

- **Y1 · A file is a copy named by its bytes' SHA-256 and its kind's extension**, `tasks/files/<sha256>.<ext>`, written under a temporary name in that directory and renamed, mode 0600 in a directory of 0700. Its id is the SHA-256. The extension is not decoration: the engine's Read tool tells an image by its name, and an asker reads the human's screenshot by this path. The alternative, a directory a task with the names given, is the composite's D3's.
- **Y2 · Seven kinds, by signature** (§29's table): PNG, JPEG, GIF, WebP; MP4, QuickTime, WebM. The name and any type a caller states are never read for it. An `ftyp` file whose brand is an image's (HEIC, AVIF) is none of them. No SVG: it is markup with no signature, and MAWS hands a window no bytes an agent chose as markup; a vector drawing is an `<svg>` inside an HTML block. No sound, PDF or text: the owner's answer was images and video (R21).
- **Y3 · The bounds**: an image 16 MiB, the most MAWS hands a window today; a video 64 MiB, a few minutes of a screen recording and what one whole read into memory may cost; 20 files on a task, 8 on a comment or an act; 2 GiB for `tasks/files/` together, checked when a copy is made by summing the directory. The total is a backstop as the 500 open tasks are, not a quota: two copies made at once can pass it by one file.
- **Y4 · A record is `{id, name, kind, bytes}`**, in a `files` member of a task, of an agent's comment and of an outcome. The member is absent or holds at least one record; a reader always gives it, `[]` where the store has none, and gives a human's comment the files of its outcome, so a surface joins nothing. An existing fixture's `after` does not change.
- **Y5 · A name is the last part of the path attached, or what the surface gave**: 1 to 100 characters, no `/`, no `\`, no control character, no lone surrogate, not `.` or `..`; distinct within its list, compared exactly. The body places a file by it (Y8).
- **Y6 · A copy is made outside the lock and published under it.** The bytes are read, hashed and written under a temporary name with no lock held: a copy can take seconds, and the lock is a leaf held briefly. Then, under the store's lock: where the final name is there, its modification time is set to now; where it is not, the temporary file is renamed to it. The sweep decides and unlinks under the same lock (Y7), so it meets a copy before its publish, when nobody has been given its id, or after, when it is a moment old; never between. A refresh of the time made outside the lock, the first draft's, could land after the sweep had already chosen the old copy. The step that names a file still checks under the lock that it is there: a staging more than a day old fails it (`file-missing`, Y12), and an agent's verb, whose copy and step are one command, cannot, so there it is exit 1 with nothing changed.
- **Y7 · A file lives while a kept task names it; the hourly duty removes the rest after a day, against what is written.** After `hourly()`'s own step has pruned tasks and its replace of the store has returned, a second step, the sweep's own, takes the store's lock, reads `state.json` as it is on disk (none: no file is named), and unlinks each file under `tasks/files/` that no task there names and whose modification time is more than a day old, and each temporary file that old. It changes no state and writes none. It is never part of the step that prunes: `step()` calls its change before it replaces the store, so an unlink made there would outlive a replace that failed, and the store would name a file that is gone. And it runs where there is no `state.json`, which `hourly()` returns early for today: a home that has only ever staged, or whose first assign failed after its copies were made, is swept too, under the same lock. So a task removed takes its files in the same call of the duty, once its removal is written; a file two tasks name stays until both are gone; a file staged for an act that never came, or replaced by a revise, goes a day later. The day is the grace between a staging and its act. Deleting at the moment a task is removed was weighed: it needs the same search for another task naming the file, and leaves staged files to a second rule.
- **Y8 · The body places a file by a Markdown image that names it**: an image whose destination has no scheme and whose last path segment, percent-decoded, is exactly a name among the task's files. So `![the console](console.png)` places it, and so does the same with the path it was attached from. It may stand wherever an image may, and twice. Any other image is drawn as it is today. An id in the body was weighed (the composite's "Since the approval").
- **Y9 · `revise` adds or replaces by name, and `--detach NAME` removes.** Replacing the whole list, as `--tag` does, would make an agent attach again what it may no longer have. `--detach` exists because a file the body no longer places still shows after it. `--detach` of a name the task does not hold is refused, exit 3. Attaching or detaching alone is a revise: the revision moves and the task reads "Updated".
- **Y10 · A comment's and an act's files are a row under its words, and a comment is plain text** (the composite's D8). `reopen --comment` and `withdraw` take no file.

**The human's files** (M1).

- **Y11 · Staging, then a line that names what was staged** (§29). `sminos task stage` reads the bytes from standard input or from a path, holds them to Y2 and Y3, copies them as Y1 says and prints the file's id, kind and size. It refuses nobody by being a session: it changes no task, and an agent that stages has only made a file Y7 removes. A `done`, a `decline` and a `comment` line may then carry `files`, one to eight of an id and a name; never an empty list, so that "no files" has one form and a line without them keeps its bytes and its digest. The bytes in the line were weighed and are the composite's D4's.
- **Y12 · The door finds each named file under the lock, in the act's own step**, after the checks it already makes (the key, an unknown id, `closed`, `stale`): a file that is not there answers `refused` (`file-missing`), kept by the key, with nothing applied. Found, the files' records go on the outcome and the outcome's `form` is 3.
- **Y13 · A human's comment that carries a file needs no words, and the store keeps a text for readers that need one** (the writer's ruling, the composite's "Since the approval"). The door takes a `comment` line with files and an empty text; a comment without files, and every decline, still says something. An installed MAWS reads a comment's text as 1 to 10,000 characters and cannot read the board otherwise (the facts above), so the comment's entry is stored with the text `(1 file)`, or `(n files)` for more, and `wordless: true`; its outcome's text is empty. A surface of this child draws a wordless comment as its files alone, an older one draws the stored text, `sminos task show` prints no words for it, and the notice, which composes from the outcome, quotes nothing (§30). An agent's comment says something with a file or without: it has words to give, and no ruling asks otherwise.
- **Y14 · The command line attaches too**: `sminos task done|decline <id>[@revision] … --attach F` and the human's `sminos task comment <id> "…" --attach F`, from a terminal that is no session, stage each file and name it in the line they make. Inside a session `comment --attach` is the agent's.
- **Y15 · A reader's JSON gives a file's record and no path; `sminos task show`'s text prints the path.** A published example cannot hold a path of the machine, and the set fixes where a file lies. The text is what an asker reads (the composite's D2), so the path is there.
- **Y16 · The notice's third form says how many files, and names none** (§30). The door marks an outcome that carries files `form` 3; the composer writes the third form only for an outcome whose `form` is exactly 3 and whose files read as a list of one to eight records, the second for exactly 2, and the first for any other. So a sminos older than version 7 tells a third-form outcome in the first form. A name is the human's file's, often a screenshot's time, and the log syncs; the count is enough to make the asker look. The start line and the ended line do not change.
- **Y17 · What agents are told is §31, word for word, and ships on review.** It adds definitions an agent cannot derive: what `--attach` takes, how a body places a file, what a block of HTML becomes, what a frame is given, and where a file's path is read. It adds no direction and no line for a failure, there being none observed (R14). The root `CLAUDE.md`'s rule for agent-facing text asks a run only for removing or weakening a rule that has an incident or an eval behind it; none is touched. The help stays within its 30 lines (the facts above).

**MAWS reading and writing** (M2 to M4).

- **Y18 · A file's bytes reach a window as data, by the surface's own authenticated path, and are drawn from an object URL.** The app reads them in pages over the wire (`taskBoard.file`); the page fetches them with its credential (`GET /api/tasks/files/<id>`). A video is read whole and played from memory: no address streams it. The alternative for video, a range-serving address, lost on both surfaces: on the page it would be an address no credential guards, since a `<video>` sends no Bearer; in the app it would be a second kind of source in main's file frames and a range read on the daemon, for a file of at most 64 MiB on the same machine.
- **Y19 · MAWS reads a file through sminos, once a file, and checks it again.** `sminos task file <id>` writes the file's bytes to standard output. It reaches the file beneath directory descriptors: the tasks' directory opened, `files` opened beneath it as a directory without following a link, the file opened beneath that without following one, a regular file within its kind's bound. No path is resolved twice, so a directory swapped for a link between a check and an open changes nothing it reads. Python has that primitive (`dir_fd`) and Node has none, which is why the read is sminos's: the first draft had MAWS open the joined path itself after an `lstat`, and `O_NOFOLLOW` guards only a path's last part. The copy, the publish and the sweep reach the directory the same way. The service runs the command once for a file, keeps the bytes in a file of its own with no name (as an upload's, Y20), reads the kind from those bytes, never from the record or a name, and answers pages from that copy; a copy idle two minutes is dropped, and the copies kept are at most 256 MiB together. A process a megabyte is what this avoids; a process a file is a fraction of a second for bytes that are then read many times.
- **Y20 · Staging through the service is an upload in pieces, handed to sminos whole.** `taskBoard.stage` begins an upload, appends pieces of at most 1 MiB, and commits; the service keeps the pieces in a file with no name (created and unlinked at once, as main's frame copies are), and at commit runs `sminos task stage -` with them on standard input. The page's route takes the whole body and does the same. One message of 64 MiB was weighed: nothing shows the wire carrying it. The service writes nothing under the sminos home.
- **Y21 · A `file-missing` is answered beside the verdicts**, as a reopen's verdict is (B6's W12): `BoardActResult`'s answered branch gains an optional `fileMissing`, the keys of the lines the door refused so. A new member of the verdict union would be a break of the wire.
- **Y22 · The wire moves once, in M2, by its minor**: two commands (`taskBoard.file`, `taskBoard.stage`) and optional properties (`files` on a task, a comment, an outcome and three lines; `fileMissing`). If the manifest's test classes any part as a break, the executor stops and reports before changing a shape.
- **Y23 · A surface draws a file and offers attaching only where both the door and the service on the present connection take files.** Two things can be older than the surface. The sminos: what decides is the `set` of the read that supplied the task (B6's W18). And the daemon: the app can be a build ahead of the daemon it is connected to, and a daemon of before this child passes the reader's `set` 7 through, drops every `files` its model does not know, has neither `taskBoard.file` nor `taskBoard.stage`, and refuses a line with files in its own `readLine`. So the reader's version alone would offer an Attach that cannot work. A board read's answer therefore says, beside the snapshot, that the service that made it reads and stages files (`files: true`, §32); `takesFiles` is true where a board read applied in the connection's present generation carried both that and a `set` of 7 or more (as `takesReopen` reads its own, B6's W19), and nothing of a file is asked of a service that did not say it. The page's server and its bundle are one build, and the page reads the same member, so one rule serves both. A frame needs nothing of sminos or of the service's files.
- **Y24 · A frame's document is composed by the surface's own page and served as it was handed.** The page and main know nothing of the board: each serves a document a page of its own surface gave it, under the frame's policy. So the same two servers serve the sheet's frames (the writer's ruling).
- **Y25 · On the page a frame is served from a second host name, by a ticket.** The page mints a ticket with its credential (`POST /api/frames`) and frames `http://sealed-frame.localhost:<port>/<ticket>`. The policy on that response makes the document's origin opaque; the host is the second seal: should a response ever go out without its policy, the document is still not of the page's origin and reads nothing of its storage. A ticket is 32 random bytes; it answers while its credential is paired and the table holds it (64 a credential, the oldest dropped; all at unpair and at stop); it is in no log.
- **Y26 · In the app a frame is a sealed token of main's file frames** (J5), whose host is its own origin by construction, and main's request filter lets its public network through and nothing else: no loopback, private, link-local, shared or tailnet address and no local name (J6's first condition). Main's frames are out of the app's renderer process, which M4 witnesses first (J6's third).
- **Y27 · The frame's policy, and how its link opens** (§33; the composite's R24 and R25, as the owner and the composite's writer ruled them on 2026-12-02). The policy is one constant for both surfaces: `sandbox allow-scripts`, the network over `https:` and `wss:` alone (with `data:`, `blob:` and inline script), no nested frame, no plugin, no base, no form. Without `allow-same-origin` its origin is opaque; without `allow-top-navigation`, `allow-forms` and `allow-popups` it moves no page, submits nothing and opens no window; and the parent's own `frame-src` holds the frame's address to the frame host or the token scheme, so the frame itself goes nowhere. A web link pressed in it opens in the owner's browser, the owner's ruling, by its parent. The frame's own script, the one that reports its height, takes every press on a link: it stops the frame from following it and posts `{ sealedFrame: n, open: <the link's address> }` to its parent. The frame component, in the parent, acts on that message only from its own frame's window, parses the address, and opens it through its host (`SealedFrameHost.open`) only where it is `http:` or `https:`, `isLocalAddress` does not call it local, and the press is that frame's (ux-wave's condition, 2026-12-01: an activation is shared with every ancestor and lasts seconds, so a press elsewhere, on the composer, would pass a bare check): the frame's element is `document.activeElement`, which a press inside the frame makes it; `navigator.userActivation.isActive`; and the frame is not spent. **One press, one open**: the parent cannot consume the frame's activation, so it keeps its own mark: an open spends the frame, and the mark clears only when focus is seen to leave the frame and come back (the parent document's `focusin` on another element, or its window's `blur` and then `focus`, after which a press inside the frame makes it the active element again). Opening a link takes focus to the browser's new tab or the default browser, so a press on a second link after returning opens it; a burst of posts after one press opens one. Any other message, address or moment opens nothing, silently. On the page the host opens it as a new tab with no opener and no referrer; in the app by the same opening `host.openLink` reaches for a link of the body's Markdown. Where M3 finds that Safari leaves the parent no live activation, Safari alone draws K42 instead, and a press on its Open does the opening.

**The drawn board** (M5 to M7).

- **Y28 · Which HTML is a frame, and which a tag in a sentence** (§36). A frame: a node CommonMark reads as an HTML block whose first tag's name is an HTML or SVG element's (a fixed list). The list is there because CommonMark takes any tag alone on a line for a block, and a placeholder such as `<your-token>` must stay text. A tag in a sentence: an opening and closing pair, in one parent, of a text-level element from a short list, with a `style` kept for five properties; `<br>` alone. Everything else is its text, by the transcript's own rule. **A block the board does not take keeps its Markdown.** With the constructs on, CommonMark makes a block of any tag alone on a line and gives it every line to the next blank one, which is the fault the transcript switched the constructs off for: the bold and the list under a `<to-human>`, or a placed picture under a `<your-token>`, would be raw text. So before it reads, the board's stage replaces each HTML block that does not open a frame by that block's own source read again as Markdown with the constructs off, in its place in the tree: those lines draw exactly as they do today, tag as text and the rest as Markdown, and an image among them is placed. A block that does open a frame keeps every line to the blank one, as the help says (§31).
- **Y29 · Only a trusted stage after the gates makes an element, and only from the board's own parse.** The remark stage marks what it read; the sanitizer and the URL gate run as they do; the stage after them builds the frame's placeholder, the file's and the allowed tag, from source positions, never by passing an agent's markup through. This is `message-ink.ts`'s pattern, and how a mark crosses the gates is the executor's. What binds is the result: no attribute and no element of the agent's reaches the board's document but the listed tags with the listed style properties, and a block's HTML reaches only `host.frame`.
- **Y30 · A frame is sized by its own report and themed at its making.** The document the surface composes holds the board's colors as CSS variables and its font, and one small script that posts the document's height to its parent whenever it changes. The parent takes a height only from that frame's own window, and holds it between 16 and 1,200 px, past which the frame scrolls inside. A change of theme makes the document again. **A frame that does not report** within `FRAME_REPORT_MS` (10 s) of its address being set is given a new ticket once (a ticket dropped as a credential's oldest answers 404, which runs no script); one that still does not report is drawn as K37. A frame is never given its document by `srcdoc`, a `blob:` or a `data:` address (J2 b, c). Every mount and every new document mints its own ticket; none is reused.
- **Y31 · Bounds on a card**: 12 frames a body, a further block drawn as its source with a sentence (K37), so a card stays within main's 32 tokens a page; a file's bytes are asked for when its place nears the view, and a video's at its press; what a card read is released when the card leaves, so the bytes held are one card's. A frame is mounted only while its place is on screen or near it, and unmounted, its token or ticket released, when its place leaves; it is made again, with a new mint, on return (J6's third condition), so a frame off screen runs nothing.
- **Y32 · The human's attaching** (§37): a file is staged when it is chosen and carried by the next act; it is checked on the surface for its kind and its bound before a byte is sent, and by sminos again; nothing is scaled down, since the asker is to read the bytes the human chose; a draft's files live in the tab and are gone at a reload (B2's P11).
- **Y35 · An unanswered line with files waits for a connection that takes them.** B2's P11 sends an unanswered line again as the same bytes, and the door's key makes that the same act. For a line with files that holds only before a door of version 7: an older door refuses the whole call for the member before it looks at the key, MAWS's service answers that as `refused`, and the memory would drop the pending key as answered, so a comment that was in fact applied could be made a second time. So while `takesFiles` is false a pending line with files is not sent: its key and bytes stay pending, the card says the act waits (K41), and no other act is offered on that card, as for any unanswered act. When a connection takes files again the same bytes go out, and the door answers the first verdict. The line is never sent with its files taken off: that would be another line under a used key, and another act.
- **Y33 · Two landings in MAWS**, as B6's W20: B7a draws nothing and can be reviewed for what it serves; B7b is what the owner's pictures are of.
- **Y34 · No model is needed to see this child work.** M8 runs the built page and the built app against the installed plugin in each rig's dry mode, the tasks assigned from the rig's shell (B6's W21).

## The look

The new parts follow the board's look as B2's and B6's documents settle it (K1 to K28): today's tokens, shapes and type, `R/ui/`'s controls, nothing styled for the board alone. The neutral parts take their look from the surface that draws them, by tokens.

**The owner's answers** (2026-12-02): "Images + video"; "Agents and you"; "Where the agent puts them", whose option said that a file the agent does not place shows in a row at the end, that clicking an image shows it full size, and that a video plays in place. Inline HTML is drawn inline, sized to its content, in the board's colors and fonts (the design put to them).

**Settled.** Every string below is this document's: it goes into `copy.ts` marked `own`, for the owner to see in the pictures.

| | what is settled | by | lands in |
|---|---|---|---|
| K29 | **A placed image** is drawn in the text at its own size, at most the body's width and 480 px tall, with its alternative text as its name for a reader that cannot see it. The pointer over it says it opens. | the owner (R23) | M5 |
| K30 | **At full size**: a dialog over the board holding the image at its own size up to the window's, its name and size in the dialog's head; Escape, the close button and a press outside close it. | the owner (R23) | M5 |
| K31 | **A video** is a tile, 16 to 9 at the width a placed image has: a play mark, its name and its size. Pressed, it is read ("Loading…" on the tile) and then plays in the tile's place with the engine's own controls. A video the engine cannot play: "This video can't be played here." | the owner (R23); the tile by this document | M5 |
| K32 | **Unplaced files** are a row after the body under the word "Attached": an image as a thumbnail 96 px tall, a video as a small tile, each with its name beneath, cut in the middle where it is long. A press does what it does on a placed one. | the owner (R23) | M5 |
| K33 | **A comment's files, and a done's or a decline's**, are the same row, without the word, under the comment's or the closing's text. A comment marked wordless is its row alone: the stored text is not drawn. | this document | M5 |
| K34 | **A file that cannot be shown** (its bytes gone, past the bound, not of its kind, or a surface with no way to read it): a tile with its name and "This file can't be shown here." | this document | M5 |
| K35 | **A frame** is drawn where its block stands, as wide as the body, with no border and no background of its own, as tall as its content up to 1,200 px. While it has not reported a height it is 16 px tall. | the owner (the design put to them) | M6 |
| K36 | **A tag in a sentence** draws as the element it is, in the body's type. | the owner | M6 |
| K37 | **A block that is not run** (the thirteenth on a card, or a surface with no way to frame): its source in a code block, under "Not run here." | this document | M6 |
| K38 | **Attaching**, under the note field of an open card, where the door takes files: a button "Attach" and, as files are chosen, a row of their tiles, each with a Remove. Pasting a picture into the field attaches it. A file being staged shows "Attaching…"; one refused shows why on its tile: "Larger than 16 MB." or "Larger than 64 MB.", "Not a picture or a video the board takes.", "The board's files are full.", "Could not be attached; try again." With a file attached, Comment can be pressed with no words; Done and Decline are as they were. | the owner (R22); the words by this document | M7 |
| K39 | **What the door answered an act with files.** `file-missing`: on the card, "A file was no longer held, so nothing was applied. Attach it again, then choose again."; the draft's files are cleared and the note kept. | this document | M7 |
| K40 | **A sent act's files** appear in the card's history as K33 draws them, once the task is read again. | this document | M7 |
| K42 | **A frame's link, where the engine gives its parent no live press** (Safari alone, and only if M3 finds it so; Y27): a bar under the frame, in the board's own interface, with the address as text, an "Open" button and a "Dismiss" one; one bar a frame, a later link replacing it; Open opens the address as a press of the body's own link does. | the composite's writer (2026-12-02) | M6 |
| K41 | **An act with files that waits** (Y35): in the place of "Send again", "Waiting to send: the board here can't take files right now.", with no button; it goes when the line is answered. | this document | M7 |

**What the answers do not show.** How a row of many files wraps at the list-beside-card width and where the board is narrow; the dark theme, which tokens carry and a frame is given; keyboard focus on a tile and in the dialog.

## Interfaces and Dependencies

Paths are from each repository's root. A name given here is the name that must exist at the end of the milestone that makes it; where an executor finds a better shape, it reports it and the controller rewrites this section.

### §29 · The files, the verbs, staging, the door and the readers at the set's version 7 (M1)

    $SMINOS_HOME/tasks/files/<id>.<ext>        a file: its bytes, mode 0600, the directory 0700; <id> the SHA-256 of the bytes, 64 lower-case hex

| kind | `<ext>` | its bytes | at most |
|---|---|---|---|
| `image/png` | `png` | `89 50 4E 47 0D 0A 1A 0A` at 0 | 16 MiB |
| `image/jpeg` | `jpg` | `FF D8 FF` at 0 | 16 MiB |
| `image/gif` | `gif` | `GIF87a` or `GIF89a` at 0 | 16 MiB |
| `image/webp` | `webp` | `RIFF` at 0 and `WEBP` at 8 | 16 MiB |
| `video/quicktime` | `mov` | `ftyp` at 4 and the brand `qt  ` at 8 | 64 MiB |
| `video/mp4` | `mp4` | `ftyp` at 4 and at 8 a brand that is neither `qt  ` nor an image's (`avif`, `avis`, `heic`, `heix`, `heim`, `heis`, `hevc`, `hevx`, `mif1`, `msf1`) | 64 MiB |
| `video/webm` | `webm` | `1A 45 DF A3` at 0 and `webm` within the first 64 bytes | 64 MiB |

    IMAGE_MAX = 16 * 2**20    VIDEO_MAX = 64 * 2**20    FILES_MAX_BYTES = 2 * 2**30
    TASK_FILES_MAX = 20       ACT_FILES_MAX = 8          FILE_NAME_MAX = 100       UNNAMED_KEPT = 86400

    // a file's record, in the store: on a task, on an agent's comment, on an outcome. The member is absent or non-empty.
    "files": [{ "id": "<64 hex>", "name": "console.png", "kind": "image/png", "bytes": 48211 }]

    sminos task assign … [--attach F]…
    sminos task revise <id> … [--attach F]… [--detach NAME]…          # detaches first, then attaches; either alone is a revise
    sminos task comment <id> … [--attach F]…                          # a session: the agent's; no session: the human's (Y14)
    sminos task done|decline <id>[@revision] … [--attach F]…          # no session: stages each, names them in the line
    sminos task stage [F|-]                                           # the bytes from F, or from standard input (the default)
        {"v":1,"set":7,"file":{"id":"<64 hex>","kind":"image/png","bytes":48211}}
    sminos task file <id>                                             # the file's bytes on standard output, and nothing else

Exits. `--attach`: 2 for a path that cannot be read, bytes that are none of the seven kinds, a file past its kind's bound, a name that breaks Y5 or stands twice in the command, and more files in the command than its bound; 3 where a revise would leave a task more than 20 files, where `--detach` names a file the task does not hold, and where the store's files are full, saying how much they hold. `stage`: 0 with its line; 2 for bytes that are none of the kinds or past the bound; 3 for full; 1 where the copy cannot be written. `file`: 0 with the bytes; 2 for an id that is not 64 hex; 3 where the store holds no such file, or what stands at its name is no regular file of a kind and its bound; nothing is printed on a refusal. A refusal changes nothing: no task is made or changed, though a copy already made stays for Y7 to remove.

    // the door's line (X2): `files` after `wake`, on done, decline and comment only; one to eight; names distinct
    {"v":1,"key":"<uuid>","act":"done","task":"t7","revision":2,"text":"","wake":null,"files":[{"id":"<64 hex>","name":"proof.mov"}]}
    // its verdict where a named file is not in the store; kept by the key
    {"v":1,"key":"…","act":"done","verdict":"refused","reason":"file-missing"}

A `files` that is empty, holds more than eight, repeats a name, or holds an entry that is not exactly an id and a name of their forms refuses the whole call, exit 2, as any line that is not the schema's. A `seen`, a `shown`, a `tell` and a `reopen` with `files` do the same. The order of the door's checks for a line with files: the key; an unknown id; `closed`; `stale`; `file-missing`; applied. Applied, the outcome gains `files` (each record's kind and size read from the copy) and `form` 3; a human's comment's entry in `comments` is as it was, its files on its outcome. A `comment` line with files may have the text `""` (Y13): its entry is then

    { "n": 3, "seq": 21, "by": "human", "at": "<time>", "text": "(1 file)", "wordless": true, "outcome": "t7.2" }      // "(2 files)" to "(8 files)" for more

and its outcome's `text` is `""`. A `comment` line with an empty text and no files, and a `decline` with an empty text, refuse the whole call as they do today.

    // the readers (X3): list, list --closed, list --all, show, waiting
    {"v":1,"set":7,"seq":31,"tasks":[ … ]}
    a reader's task:     "files" always ([] where the store has none)
    a reader's comment:  "files" always: an agent's own; a human's, those of the outcome its `outcome` names
    a reader's outcome:  "files" always
    `waiting`'s rows are a projection of what is owed, with no comment or outcome whole: they carry `set` 7 and no `files`

    sminos task show t7, as text: after the body,
        files
          console.png  image/png  47 KB  <the copy's full path>
    and in its history, under the line of a comment or an act that carries files, one line a file:
            file  proof.mov  video/quicktime  12 MB  <the copy's full path>

In the tasks' code: `SET = 7`; `LINE_FIELDS` stays the fields an act must carry, with `files` the one member a `done`, a `decline` and a `comment` may also carry; the kinds, the copy, the bounds, staging and the sweep are a module of their own, `S/sminos_task_files.py`, which the tasks' module calls; it takes the store's lock for a publish and for the sweep, each a step that writes no state and makes no store, and no other lock. The published set (X1) at version 7: the schemas for the store, the line, the verdict and the readers; a new `schema/stage.schema.json`; `examples/` with a task, a comment and an outcome that carry files, a line of each of the three acts with files, the `file-missing` verdict and a `stage` answer; in `examples/invalid.json`, a `done` with `files: []`, one with nine, and a `reopen` with `files` (a repeated name is in `examples/rejected.json`: the schema's subset has no `uniqueItems`, so the schema takes that line and the door refuses it); the README's "Versions", the table above with its bounds, where a file lies, and the readings (the member absent or non-empty; a comment's text never empty); fixtures, one step each, whose `before` and `after` homes hold `tasks/files/` (a fixture's file is its signature's bytes and a few more, never a picture of anything), and whose `case.json` may carry two new members, since today a step's standard input is text and its home's `tasks/state.json` the only thing compared: `cwd`, a directory of the fixture (`src/`) that the replay copies and runs the command in, so that `--attach console.png` in `argv` names `src/console.png`; and `stdinFile`, a file of the fixture whose bytes are the command's standard input, `stdin` being null. A replay then holds the step to its files as well as its state: the names under the home's `tasks/files/` are exactly those under `after/tasks/files/`, and each file's bytes are equal. The fixtures: an assign with two files, a revise that replaces one by name and detaches another, an agent's comment with a file, a `stage`, a done with a staged file, a comment by the human with one and words, a comment by the human with one and none, a `file-missing`, the same line twice, and a `tell` of a third-form outcome; the grammar (§30). No fixture holds `show`'s text with a path. The store's `version` stays 1.

**As built (M1).** A file is held only where its bytes, read from the copy, are its extension's kind within its bound: anything else at its name (a link, a directory, other bytes, past the bound) is `file-missing` at the door and exit 3 from `file`. An agent's verb publishes its copies inside the step that names them (one hold of the lock); `stage`, and the terminal's human `--attach`, which stages, take the lock for the publish alone. The sweep counts as named every `id` in any `files` list under the store's `tasks`, sweeps nothing where the store cannot be read or is of a newer `version`, and leaves a lock it cannot have in 10 s to the next hour; `hourly()`'s prune now answers an `OSError` from its replace as a problem line, so the sweep still runs. `stage`'s exit-2 messages: `<what> is larger than 16 MB, the most for an image` (64 MB, a video), which M2 reads as `too-large`, and `<what> is no image or video the board takes (PNG, JPEG, GIF, WebP; MP4, MOV, WebM)`. `show`'s sizes: `N bytes` under 1 KB, `N KB` under 1 MB, `N.N MB` under 10 MB, `N MB` above. The schemas' `set` is at least 7. A fixture's files are a signature, a NUL and `fixture: <label>`, so none is UTF-8. `case.json`'s `cwd` and `stdinFile` appear only where used. The set: 54 cases, digest `9e6a64367787a3c22b38dba14cb5843742329e0133e6bf9fae2bcac2686ad419` at M1's head (M2 pins it from the merge commit). B5's harness ships the new words as `words-v4`, its default; a later change to `human_help.txt` needs a words version there too. The older-writer proof runs the set-6 sminos taken from git at `d3d4fcda9`; the hosted gates check out one commit deep, so there it skips with its reason and it runs in a full checkout, as M1's evidence records.

### §30 · The notice's third form (M1)

    notice-3  = "[tasks v3] The human " word ", " clause said attached tail       ; for an outcome whose `form` is 3 (Y16)
    attached  = " They attached 1 file."  /  " They attached " n " files."       ; n from 2 to 8: the outcome's files
    word, clause, said, tail, words: the second form's, as B6's §24 fixes them

    [tasks v3] The human marked t8 done, a task you assigned: "the console looks like this now". They attached 1 file. The task whole: sminos task show t8
    [tasks v3] The human marked t8 done, a task you assigned. They attached 2 files. The task whole: sminos task show t8
    [tasks v3] The human commented on t4, a task your subagent a1b2c3d4e5f60718 assigned: "this is what I see". They attached 1 file. The task whole: sminos task show t4
    [tasks v3] The human commented on t4, a task you assigned. They attached 1 file. The task whole: sminos task show t4
    [tasks v3] The human declined t9, a task assigned by the conversation this one replaced at a /clear: "<1,499 code points>…". They attached 1 file. Their words are cut here; the rest is in the task: sminos task show t9

The one composer stays `notice_text(clause, task_id, outcome, agent=None)`. The door writes `form` 3 on an outcome with files and 2 on any other; the composer reads it as Y16 says. The grammar holds three forms: the first's and the second's patterns for a reader stay as they are, and the third's is written beside them by the generator's author, capturing the task's id and the count, with the five examples above, a comment with no words among them, which the third form alone has (Y13): the stored `(1 file)` is never its `words`; `grammar/texts.near-misses.json` gains texts close to the third form that no pattern may read (a count of 0 or 9, "1 files", the sentence after the tail). The start line and the ended line are byte for byte what they were.

### §31 · What agents are told (M1)

`task/cli/human_help.txt`, whole, 30 lines (the HTML paragraph written for the owner's rulings of 2026-12-02 on a frame's network and links: the web over https, the public internet alone in the app, and no link to a local address opened; they are definitions an agent cannot derive, and ship on review as Y17 says); `docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`'s "The help text" and "The skill" are brought to these texts, with one line saying B7 added the definitions and ran nothing. The `--body-file` entry is the composite's R26, later than M1: it took a line, and the help gave up the blank line before its paragraph on HTML to stay at 30.

    The human's task board (this machine's, kept by sminos; these work in any directory). An act only the human can
    do is a task on the board even when no work waits on it: a message scrolls past, and the board is the list they
    work from.

      task assign-human --class blocking|needed|optional --title "..." [--body-file F|-] [--due YYYY-MM-DD] [--tag x]...
                        [--attach F]...
            a task for the human; prints its id and the line they will see, and returns at once
            --class      blocking: you cannot go on without it; needed: it must be done at some point; optional
            --body-file  the body, Markdown, from a file or from standard input (-): a guide the human follows with none
                         of your context. Each act in order with what it takes (the command to paste, the page and where
                         to click, the value to enter) and what they will see; why; and how the human knows it is done
            --attach     an image (PNG, JPEG, GIF, WebP) or a video (MP4, MOV, WebM), copied to the board. The body
                         places it where it writes ![what it shows](the file's name); one it does not place shows
                         after the body
      task show t7 [--json]            the task whole: its body, its comments, what the human did and their words,
                                       and each file with the path of its copy
      task list --human [--mine] [--closed|--all] [--json]    the board, blocking first
      task revise t7 [--title ...] [--body-file F|-] [--class ...] [--due ...|--no-due] [--tag x]... [--no-tags]
                     [--attach F]... [--detach NAME]...
            change a task you assigned; the human sees it marked Updated. A file attached under a name the task
            holds replaces that one
      task comment t7 "..." | --body-file F|- [--attach F]...    a comment on an open task, its files shown under it
      task withdraw t7 [--reason "..."]          take back a task you assigned
      task reopen t7 --comment "..."             put a task the human marked done back on the board, saying why
    HTML in a body: a block of it (from a line that opens with a tag to the next blank line) is drawn on the card in a
    frame of its own, as tall as its content, where scripts run and reach the web over https (in the app, the public
    internet alone), and a web link pressed opens in the human's browser; a link to a local address (localhost, a
    private or tailnet one) opens nothing from a frame, so it goes in the Markdown outside the block. A frame has the
    board's font and its colors, as var(--fg), var(--fg-muted), var(--bg), var(--bg-raised), var(--border) and
    var(--accent). A tag inside a sentence (<span style="color: ...">, <b>, <mark>, <kbd>) styles its text.

`task/skills/human-tasks/SKILL.md` gains two items at the end of its list, and its description is unchanged:

    - A task and a comment carry images and video (`--attach`), and the human
      attaches them to what they do. The body places a file where its Markdown
      names it, `![the console](console.png)`; `sminos task show t<n>` prints
      the path of each file's copy, the human's among them.
    - A block of HTML in the body is drawn in a frame on the task's card, where
      scripts run and reach the public internet over https. `task --help` says
      what a frame is given.

`sminos task <verb> --help` (argparse's) says of `--attach`, on each verb that takes it: "an image (PNG, JPEG, GIF, WebP) or a video (MP4, MOV, WebM) to copy to the board (repeatable)", and for `done` and `decline` opens it with "the human's: " (one `comment` parser serves the agent's and the human's comment, so its `--attach` help is unprefixed and true of both). `--detach`: "a file's name, to take it off the task (repeatable)". `stage`: "copy a file into the board's store and print its id; a surface's, before the human's act that names it". `file`: "print a file's bytes; a surface's". The start guide's line and the skill's description do not change.

### §32 · The model, the service and the wire in MAWS at the set's version 7 (M2)

    test/fixtures/task-board/set/, PROVENANCE.md      the set at version 7, copied from M1's merge commit; the digest the pin's test recomputes

    src/shared/attached-files/kinds.ts                neutral: imports nothing of the board or the sheet
      ATTACHED_KINDS, AttachedKind                    §29's seven
      kindOfBytes(head: Uint8Array): AttachedKind | null        §29's signatures, over the first 64 bytes
      extensionOf(kind), isVideo(kind), boundOf(kind)           §29's extensions and bounds
      AttachedFile                                    { id: string; name: string; kind: AttachedKind; bytes: number }
      ATTACHED_PAGE_BYTES = 1024 * 1024               the most one read or one piece of an upload carries

    src/shared/task-board/model.ts
      SET_FILES = 7; setTakesFiles(set)               as SET_REOPENS and setTakesReopen
      BoardFileSchema                                 { id: 64 hex, name: Y5's, kind: AttachedKind, bytes: integer from 0 }
      BoardTaskSchema                                 + files?: BoardFile[] (at most 20)
      CommentSchema, OutcomeSchema                    + files?: BoardFile[] (at most 8); CommentSchema + wordless?: boolean (Y13)
      BoardActLineSchema                              done, decline, comment: + files?: { id, name }[] (1 to 8, names distinct), each object strict;
                                                      a comment's text may be empty where it has files, and only there
      BoardFileMissingSchema                          §29's verdict
      BoardActResultSchema, its answered branch       + fileMissing?: string[]       the keys (Y21)
      BoardRead, TaskRead, their answered branches    + files?: true        Y23: set by a service that reads and stages files; absent from any other
      BoardFileReadSchema                             { ok: true, kind, bytes, content } | { ok: false, why: 'gone' | 'failed' }
      BoardStageSchema                                the answers of §32's stage steps
    src/shared/task-board/lines.ts
      doneLine, declineLine, commentLine              take `files?`; lineText writes `files` last and only where there is one; readLine reads it

    src/services/task-board/files.ts
      held copies                                     Y19: a file's bytes as `sminos task file` printed them, in a nameless file of the daemon's own; its kind
                                                      read from them; pages answered from it; dropped idle two minutes; at most 256 MiB kept
      uploads                                         Y20: begin, append, commit, drop; at most 4 open, one idle 10 minutes dropped, one past VIDEO_MAX refused
    src/services/task-board/cli.ts
      runBoard                                        its input may be bytes read from a descriptor, for `stage`; its output may be written to a descriptor,
                                                      bounded at VIDEO_MAX and one byte, for `file`
    src/services/task-board/service.ts
      file(id, offset, length): Promise<BoardFileRead>          length at most ATTACHED_PAGE_BYTES; `content` base64; `bytes` the file's size
      stageBegin(): { ok: true; upload: string } | refusal
      stageAppend(upload, piece: Uint8Array): { ok: true } | { ok: false; why: 'gone' | 'too-large' }
      stageCommit(upload, allowed?): Promise<{ ok: true; file: { id; kind; bytes } } | { ok: false; why: 'kind' | 'too-large' | 'full' | 'gone' | 'old-sminos' | 'failed'; message: string }>
      stageDrop(upload): void
      stageBytes(bytes, allowed?)                     the three in one, for the page's route
      act(lines)                                      a `file-missing` verdict is read under its own schema and its key answered in `fileMissing`

    the wire (src/shared/ipc/schema/task-board.ts and the eight places)
      'taskBoard.file'    input { id, offset, length }                                   output BoardFileRead         grade { floor: 'view', byEffect: true }
      'taskBoard.stage'   input { step: 'begin' } | { step: 'append', upload, content } | { step: 'commit', upload } | { step: 'drop', upload }
                          output BoardStage                                                                           grade { floor: 'approve', byEffect: true }

    test/support/fake-sminos-board.mjs
      plays the pin's version 7: `stage` (the copy into its scratch home's tasks/files/, the kinds and bounds as §29), `file`, a line's `files` and
      `file-missing`, the readers' `files`, an outcome's `form` 3. FAKE_SMINOS_BOARD_SET at 6 is an older sminos as it reads: no `stage`
      and no `file` (exit 2), a line with `files` exit 2, `set` 6, and a task's stored `files` handed on as the store holds them

`taskBoard.stage` is `approve` because a staging writes on the machine as an act does; both commands have `NO_RULE` rows (J4) and budgets in `src/services/command-budgets.ts` (`file`: the readers'; `stage`'s commit: the act's). `commit` and `stageBytes` ask `allowed` immediately before `sminos` is started, as `act` does. `stageCommit`'s `why` follows `stage`'s exit: 2 with a message naming the bound is `too-large` and any other 2 is `kind`, except that a sminos that knows no `stage` is `old-sminos`; 3 is `full`. A read that carries no `set`, or one under 7, or no `files: true`, gives no task files, whatever its tasks carry (Y23). The history's words for the minor: "the Task Board's B7 (M2): taskBoard.file, taskBoard.stage, files on a task, a comment, an outcome and a line, and taskBoard.act's fileMissing".

**As built (M2).** The file methods are an interface of their own, `TaskBoardFiles`; `createTaskBoardService` answers `TaskBoardService & TaskBoardFiles`, so a caller that serves no file implements none. Held copies and uploads live in the daemon profile's `task-board-copies` directory (`deps.copies`, required), each name unlinked at once. `readTakesFiles(set, files)` in `model.ts` is Y23's one rule (a `set` of 7 or more and the service's `files: true`), which M3 to M7 read. The stage refusals are `BoardStageRefusal.why` = `busy | gone | too-large | kind | full | old-sminos | failed`: `busy` for a fifth open upload and for `sminos task stage`'s exit 75 (the store's lock; "The board was busy; try again."); `stageBegin` refuses `busy | failed`; `stageAppend` refuses `gone | too-large | failed`; `allowed` false at a commit is `failed` and drops the upload. An older sminos is told by exit 2 with argparse's `invalid choice: 'stage'`, too-large by ` larger than ` in its message, any other exit 2 is `kind`; `file`'s exit 2 is `gone`, as its exit 3. `runBoard(cli, args, input: string | { fd }, timeoutMs, sink?: { max; write(piece, at) })` runs bytes through `spawn`, text as before. `WIRE_MINOR` is 74. The stand-in plays version 7 by default; the rigs still choose 6. A stand-in that moves more than a pipe's buffer loops its reads and writes (a parent's pipe can be non-blocking on Linux). The wire's fingerprint covers the engine host's commands alone, so `taskBoard.*` leaves it unmoved.

### §33 · The page server (M3)

    src/shared/sealed-frame/policy.ts                 neutral
      SEALED_FRAME_POLICY = "sandbox allow-scripts; default-src https: wss: data: blob: 'unsafe-inline' 'unsafe-eval'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
      SEALED_DOCUMENT_MAX = 256 * 1024                bytes of a frame's document, as UTF-8
    src/shared/sealed-frame/local-address.ts          neutral; imported by main's request filter and by R/sealed-frame/
      isLocalAddress(url: string | URL): boolean     J6's first condition's set, on the address as written (§34's tests)
      LOCAL_ADDRESS_CASES                             the one table of cases both callers' tests read

    src/mawsd/sheet-page/headers.ts
      FRAME_HOST = 'sealed-frame.localhost'; frameOrigin(port)
      STANDING_HEADERS                                + frame-src <frameOrigin(port)>; + media-src blob:
      FRAME_HEADERS(port)                             Content-Type text/html; charset=utf-8 · Content-Security-Policy SEALED_FRAME_POLICY and
                                                      "; frame-ancestors <pageOrigin(port)>" · X-Content-Type-Options nosniff · Referrer-Policy no-referrer
                                                      · Cache-Control no-store. No X-Frame-Options, and none of the page's own policy
    src/mawsd/sheet-page/checks.ts                    the routes below; a request whose one Host is the frame host is routed to `frame` or refused 404,
                                                      and a request for `frame` under any other Host is 404
    src/mawsd/sheet-page/frames.ts                    the tickets (Y25) and the two frame routes
    src/mawsd/sheet-page/board-routes.ts              the two file routes

| route | host | checks | answers |
|---|---|---|---|
| `GET /api/tasks/files/<id>` | the page's | the credential; another's Origin refused; the board on | 200, the file's bytes, written in pages from the service's held copy, `Content-Type` its kind as the service read it from the bytes (one of §29's seven, never from a name or the request; J1 a), `Cache-Control: no-store`, the standing headers; 404 for `gone` and for an id that is not 64 hex |
| `POST /api/tasks/files` | the page's | the credential; the page's Origin; the board on; `paired()` again before the service; one body read at a time a credential (J1 b) | the body is the bytes, at most `VIDEO_MAX`: a `Content-Length` past it is 413 before a byte is read, and a body with none is counted as it is read and 413 at the bound; 429 `{"why":"busy"}` while another of the credential's is read; 200 with `stageBytes`'s answer |
| `POST /api/frames` | the page's | the credential; the page's Origin; `paired()` again | the body is the document, UTF-8, at most `SEALED_DOCUMENT_MAX`; 200 `{ "url": "<frameOrigin>/<ticket>" }`; 413 |
| `GET /<ticket>` | the frame host | none: the ticket is the capability | 200, the document as it was handed, with `FRAME_HEADERS` on this and on no other route; 404 for any other path, method or unknown ticket |

The frame routes are served whenever the page server listens, with the board on or off, and `POST /api/frames` is not gated on the board (J2 c). The page server's deadlines stand (J1 c): its `requestTimeout` is 30 s, server-wide, and a 64 MiB body over loopback is staged in well under a second, so no route has a deadline of its own. M3 records one measured stage of a `VIDEO_MAX` body; where that time comes near 30 s it goes to the holder before the server-wide value is touched, since the sheet's C4 slow-reader defence rests on it. A ticket is 43 base64url characters. No route here parses or changes a document, and none writes a ticket, a document or a file's id to a log.

**As built (M3).** `FRAME_HEADERS(port)` in order: the policy with `; frame-ancestors http://sheet.localhost:<port>`, `Content-Type`, `nosniff`, `no-referrer`, `no-store`. `hostOf` reads exactly one Host and names it the page's, the frame's or neither (421). On the frame host only `GET /<ticket>` (43 of `[A-Za-z0-9_-]`, the query dropped) answers, from `frames.ts`'s `serve` alone; any other path, method or upgrade is 404 under the standing headers, which forbid framing. Tickets and the stage route's `busy` are kept by the browser's pairing id; a ticket answers only while `pairing.valid(browser)` holds, a read that counts no use and writes nothing (the pairing is otherwise the holder's, unchanged), and every mint and every ticket load drops the tickets of any browser `valid()` no longer holds; a mint after the server's stop is 503 and stores nothing; `FRAME_TICKETS_MAX = 64`. `busy` holds from a staging's admission to its answer, so the daemon holds one body a browser. A file read that is `failed` is 503 `{"why":"failed"}`. The shared body reader is `respond.ts`'s `readBody`, which lets go of its chunks and listeners when a read settles; the sheet's routes share it, by the holder's yes (2026-12-04). `isLocalAddress` also calls local `0.0.0.0/8`, `::`, a name of one label, and an address that does not parse (narrower than J6's list, never wider). `spine-root.ts`'s `taskBoard` type is `TaskBoardService & TaskBoardFiles`. A `VIDEO_MAX` staging over loopback took 694 and 496 ms on the hosted runner (J1 c). The browser suite makes its HTTPS certificate at run time with `openssl`; no key is committed. The mini's check is `pnpm --filter sheet-page check:sealed-frame-browsers`, one line a browser.

**The mini's check** (2026-12-03, at `b72065acd`, Google Chrome 158 and Safari 27 on macOS): in both the frame loaded from `sealed-frame.localhost` with an opaque origin, and a press in it left the parent's activation live with the frame the active element, while a post with no press found none. So K42 is not built: no browser of the owner's needs it.

**A trap for every later witness of a press** (M3's discovery): Playwright runs each `evaluate`, locator action and binding reply as a user gesture (CDP `userGesture: true`), which makes the page active for about 5 s and, through activation's spread, every frame's parent too. A no-press or press-outside case with an evaluation in the seconds before it passes for the wrong reason. M3's pattern holds: read the parent's records through the console, press with the mouse at a known position, and let the unasked post come seconds after the last evaluation. Playwright's focus emulation also leaves a frame focused when a tab opens; a real browser blurs it, which the one-press mark counts on.

### §34 · Main (M4)

    src/shared/ipc/schema/layout.ts          'layout.sealedFrame'  input { document: string, at most SEALED_DOCUMENT_MAX }  output { token, url }
    src/main/file-frames/source.ts           memorySource(bytes): ByteSource       its identity fixed
    src/main/file-frames/tokens.ts           FrameFixed + sealed?: true
                                             FrameTokens + sealedOf(host: string): boolean      the lookup's producer: true for a host that is a held sealed token
    src/main/app.ts                          hands `fileFrames.tokens.sealedOf` to installStorePolicies, beside the `ownerOf` it hands today
    src/main/artifacts/index.ts              installStorePolicies(env, appUrl, ownerOf?, sealedOf?) hands it to installFramePolicies for both partitions
    src/main/file-frames/index.ts            registers 'layout.sealedFrame': a token for the asking page, name 'frame.html', framed 'html',
                                             mime 'text/html; charset=utf-8', csp SEALED_FRAME_POLICY, source memorySource; 'layout.releaseFrame' as it is
    src/render/store-serving.ts              + SEALED_FRAME_POLICY (re-exported from @shared/sealed-frame/policy)
    src/render/policies.ts                   installFramePolicies(session, env, appOrigin, ownerOf?, sealedOf?) gives it to shouldCancelRequest, which makes
                                             J6's one passage from it; with no `sealedOf` (the render host's partitions pass none) nothing passes
    src/main/csp.ts                          media-src 'self' maws-artifact: blob:
    src/main/window.ts                       not edited: a sealed frame has no `allow-popups`, so it asks no window of main (Y27)
    src/render/policies.ts (the same)        a request beneath a sealed frame passes only where it is http:, https:, ws: or wss: and
                                             `isLocalAddress` (@shared/sealed-frame/local-address) does not call it local

A sealed token counts against `FRAME_TOKENS_MAX` as any token. The passage is for a request whose frame lies beneath a sealed token's frame and beneath no other store frame, to an address that is not local (J6's first condition); a request for `maws-artifact:` from it is judged as today (its own token alone).

**As built (M4).** `layout.sealedFrame`'s document is bounded in UTF-8 bytes by the schema, so the router refuses an oversized one before main sees it; it answers `{ token, url }` with `url` `maws-artifact://<token>/frame.html`; main's refusals are `too many file frames in this window` and `the window that asked has gone`. One token table, with `FrameFixed.sealed?: true`; `sealedOf(host)` is true only for a held sealed token. `policies.ts` exports `beneathSealedFrame(frame, sealedOf): boolean | null`; `shouldCancelRequest` is given `sealed` as `undefined` (the render host, no sealed tokens), `null` (the frame cannot be read, or none is named) or a boolean. **One rule beyond §34's text**: in main's partitions, a request whose frame cannot be read and whose initiator is opaque is cancelled when its address is a local web address (before, such a request passed, every store frame having no network); it only cancels more. The mini's first run (at `c0e93fced`) found a sealed frame in a process of its own (`samePid: false`) and a press in it reaching the app page's renderer, so neither of M4's stops fired. MAWS's tracker gains DNS rebinding's row (J6).

### §35 · Files drawn (M5)

    src/shared/attached-files/host.ts        neutral
      AttachedFileHost      { file(id: string, kind: AttachedKind): Promise<{ ok: true; url: string; release(): void } | { ok: false; why: 'gone' | 'failed' }> }
                            // the bytes as an object URL of the surface's making; release revokes it
    R/attached-files/       neutral: imports R/ui/, tokens and @shared/attached-files, nothing of the board or the sheet
      AttachedFile.tsx      props { file: AttachedFile; host: AttachedFileHost | null; as: 'placed' | 'tile'; words } — K29, K31, K34
      AttachedFiles.tsx     a row of tiles (K32, K33)
      FullSize.tsx          K30
      index.ts              the directory's only door, with the `words` type: every string a prop, so a surface brings its own copy

    src/shared/task-board/body.ts            the one reading of a body (X8): the board's own, imported by no neutral part
      fileOfImage(destination: string, files: BoardFile[]): BoardFile | null       Y8
      readBody(tree: mdast Root, files: BoardFile[]): BodyReading                  over the tree the Markdown pass itself parsed
      BodyReading   { marks: BodyMark[]; unplaced: BoardFile[] }                   unplaced: the files no `file` mark names, in their order
      BodyMark      { kind: 'file'; node; file: BoardFile }                        M5: an image node that names a file
                    (M6 adds the `frame` and the `tag` marks, §36)
    R/task-board/body-ink.ts                 the `decorate` pair for a body. Its remark stage calls readBody on the pass's own tree, once; it decorates
                                             from the marks and from nothing else, and hands the same reading up (`onRead`)
    R/task-board/TaskMarkdown.tsx            props gain `files: BoardFile[]`, `host` wide enough for a file, and `onRead(reading)`; passes Markdown `image` and `decorate`
    R/task-board/TaskCard.tsx                the row after the body, drawn from the reading's `unplaced` and from no second look at the body; the rows under
                                             a comment and under a closing; `files` taken only from a read that allows (Y23)
    R/task-board/host.ts                     TaskBoardHost extends Partial<AttachedFileHost>; + readonly takesFiles: boolean
    apps/sheet-page/src/board/host.ts        file: GET /api/tasks/files/<id> with the credential, the answer's blob as an object URL
    R/task-board-app/host.ts                 file: taskBoard.file in pages until `bytes` are read, each page's `bytes` and `kind` equal to the first's
    R/transcript/view/markdown/Markdown.tsx  J8's `image` prop

There is one reading. What is drawn in the text and what stands in the row after it both come from the one `BodyReading` of the one tree, so a file is in exactly one of the two places and can vanish from neither. Until a body's reading has arrived the row draws nothing. A host with no `file` draws K34.

**As built (M5).** `AttachedFileHost.file(id, kind, signal: AbortSignal)`: a card left ends a read still running (the page aborts its fetch, the app stops paging), and a load that settles after its scope let go releases its URL at once. Whether a card draws files comes from its read, not its host: `cardOf` and `chosenOf` answer `files: true` through `readTakesFiles`, and `TaskBoard` passes it to `TaskCard` (one optional field, so `store.ts` and `BoardView.tsx` are untouched); `host.takesFiles` is not added here, M7 adds it where attaching first reads it. The scope that reads each file once is the card, keyed by task id (`<AttachedFileScope key={task.id}>`): the placed picture, its tile and its full size share one read and one URL, and a card left releases them all. A placed image travels the gates as a positioned `span`, matched after them by its exact source offsets and made an `img` from the mark alone, named by the file's name (names are distinct within a task, ids need not be); only `image` nodes are placed, reference images stay chips, and a malformed percent escape is compared as written. Streamdown 2.6 caches a processor by its plugins' function names and options' JSON, so each decorate pair is named `taskBodySource<n>`/`taskBodyInk<n>` with n never reused (the latest 32 file lists kept, 8 texts each). `FullSize`'s props are `{ children }`, the picture's press as its Radix `Trigger`; opening focuses the dialog itself, because a `NamedGlyph` close's tooltip is a dismissable layer that would take the first Escape (any dialog whose first control is a `NamedGlyph` meets the same). A picture loads when within 600 px of view, a video only on its press, and a pressed row video plays at the row's full width. A wordless comment's stored text is hidden only where files are drawn. The neutral-boundary lint covers the `sealed-frame` directories too. `e2e:cross-build` has no Task Board scene, so the older-daemon line of M5's proof (and M7's) is carried by the app store's unit test of set-7 reads without `files: true`; the wire's additivity is cross-build's since M2. From review: a placed file inside a link is drawn just after the link, the link kept; a lost grant replaces the card's file scope without remounting the card; an app read left ends the renderer's wait at once, a page already sent finishing in main; `AttachedFile` keys its state by id and name; a picture that fails to decode draws K34 and offers no full size; full size's close is a plain button with no tooltip. Streamdown 2.6.0's top-level memo ignores `remarkPlugins`, `rehypePlugins` and `components` (it compares `plugins` by identity), so a new file list under an unchanged body would never re-run the pass; Markdown is keyed by `BodyInk.name`. **For M6:** that key remounts the whole body when any file changes, which stops an unchanged placed video or closes a full size open beside it, and would reload a frame; before M6's frames, hand Streamdown a memoized `plugins` object per decorate pair instead of keying the subtree, and prove an unchanged placed control survives an unrelated file-list change.

### §36 · HTML drawn (M6)

    src/shared/task-board/body.ts            the reading extended; board-local, which the sheet's C9 does not take
      FRAME_ELEMENTS        the HTML standard's element names, `svg` and `math`
      opensFrame(block: string): boolean           the block's first tag is an opening tag of one of them (Y28)
      INLINE_ELEMENTS = ['span','b','i','em','strong','u','s','mark','sub','sup','small','kbd','code','br']
      INLINE_STYLE = ['color','background-color','font-weight','font-style','text-decoration']
      inlineStyle(style: string): Record<string, string>       the listed properties whose value is 1 to 64 of [#A-Za-z0-9 (),.%-] and holds
                                                               no `url` and no `expression`; `var(--fg)` and the other five frame names pass
      BodyMark  + { kind: 'frame'; node; n: number; html: string }            an HTML block that opensFrame, the n-th of the body
                + { kind: 'tag'; open; close; element; style }                a pair of INLINE_ELEMENTS in one parent, its style through inlineStyle
      readBody  gives those marks too, after the stage has given back the blocks it does not take (Y28)

    src/shared/sealed-frame/                 neutral: the frame itself, and nothing of which HTML is one
      document.ts    FRAME_VARS = ['--fg','--fg-muted','--bg','--bg-raised','--border','--accent']
                     FrameTheme { scheme: 'light' | 'dark'; font: string; vars: Record<(typeof FRAME_VARS)[number], string> }
                     sealedDocument(html: string, theme: FrameTheme, n: number): string
                     readHeight(data: unknown, n: number): number | null       a frame's own message, its height held to 16 to 1,200
      host.ts        SealedFrameHost { frame(document: string): Promise<{ ok: true; url: string; release(): void } | { ok: false }>;
                                       open(href: string): void }      the surface's opening of a checked web address (Y27)
      readMessage(data: unknown, n: number): { height: number } | { open: string } | null      the two shapes and nothing else
    R/sealed-frame/                          neutral
      SealedFrame.tsx   props { html: string; n: number; host: SealedFrameHost | null; theme: FrameTheme; fallback: ReactNode }
                        an <iframe sandbox="allow-scripts" referrerpolicy="no-referrer"> at the host's address; acts on a message only where its
                        `source` is this frame's own contentWindow, and only on readMessage's two shapes; an `open` is parsed with URL and its
                        `href` handed to host.open only where it is http(s), not isLocalAddress, the iframe is document.activeElement,
                        navigator.userActivation.isActive, and the frame is not spent (one press, one open; the mark clears on a focus
                        seen to leave the frame and return) (Y27);
                        where M3 found the engine (Safari) leaves no live activation, it draws K42 instead, one bar a frame host, a new post
                        replacing the last; releases at unmount and when the document changes; mints at every mount and every new
                        document; FRAME_REPORT_MS = 10_000 with no report: one new mint, then `fallback` (Y30, J2 b, c)
      useFrameTheme()   the six variables and the font read from the surface's computed tokens, each mapped to the token of that meaning
      index.ts

    R/task-board/body-ink.ts                 + the HTML, from the reading's marks alone: a `frame` mark becomes a frame's place, a `tag` mark that element
                                             with its style; anything the reading did not mark is left for the transcript's own rule
    R/task-board/TaskMarkdown.tsx            passes Markdown `html: 'constructs'`; draws at most FRAMES_MAX = 12 frames a body, a further block as K37
    R/task-board/host.ts                     TaskBoardHost extends Partial<SealedFrameHost>
    apps/sheet-page/src/board/host.ts        frame: POST /api/frames with the credential → its `url`; release forgets it
    R/task-board-app/host.ts                 frame: layout.sealedFrame → its `url`; release: layout.releaseFrame
    R/transcript/view/markdown/Markdown.tsx, sanitize.ts     J8's `html` prop

`sealedDocument` writes, in this order: the doctype; a `<meta charset="utf-8">`; one `<style>` setting `color-scheme`, the six variables on `:root`, and on `html, body` no margin, a transparent background, `color: var(--fg)` and the font; one `<script>` that posts `{ sealedFrame: n, height }` to `parent` with `'*'` at load and at every resize of the document's element, and that takes every press on a link of the document (Y27): it prevents the frame's own following of it and posts `{ sealedFrame: n, open: <the link's resolved address> }` to `parent` with `'*'`; then the block, as written, as the body. A variable's value and the font are written only where they are 1 to 64 of `[#A-Za-z0-9 (),.%'"-]`. Nothing else is added to a block and nothing is taken from it.

**As built (M6).** A frame's place is drawn through J8's `image` component, an `img` carrying only `data-task-frame=<n>`, so J8 grows by `html` alone and the block's HTML reaches only the frame's host. `html: 'constructs'` drops `remarkLiteralHtml` for that caller alone, `sanitize.ts` unchanged; Streamdown is handed a memoized `plugins` object per decorate and `html` pair instead of a keyed subtree, so a new file list re-runs the pass and remounts nothing (a stateful control and a frame both survive it). `TagMark.close` is `Html | null`: `<br>` is drawn as Markdown's break. Tag pairs are read only in paragraphs, headings and cells; a block whose first tag is a frame element (an HTML standard name, `b` among them) is a frame, and only a block the reading does not take is given back to Markdown, parsed with the body's reference definitions in scope so a reference link in it resolves as in the transcript. The scope runs one way: a definition that only appears once a block is given back (one inside a `<your-token>` block, under a heading) does not resolve a reference elsewhere in the body, which was read before the give-back; recorded at M6's review as a narrow limit of Y28's parity, rare in a task's body. `style` is read quoted or unquoted, through the same allowlist. `FrameTheme.font` is one CSS `font` value, the prose's size and the interface's family. `readMessage` lives in `document.ts` beside `readHeight`. A mint that fails, that answers an address of another scheme or origin than the host's frame address (never `blob:`, `data:` or `srcdoc`, refused by the component itself), or that passes its own deadline, counts as one of the two tries; each try gets an iframe of its own, so a retired document's late report cannot count for the next. A placed file whose mark cannot cross the position-based gate stays in the row. `mdast-util-from-markdown` is declared (a devDependency, as every library the renderer bundles). The page host's `release` does nothing: no ticket address is kept past its mount, every mount and every new document mints, and the one re-mint after an unreported 10 s covers a ticket the 64-a-browser cap evicted (the sheet holder's note). A block's script that reports what it could reach yields before reporting, since a refused `fetch` rejects before its `securitypolicyviolation` event. Lane-a's cases assert the seal by the block's own report, not an empty console (a sealed frame's refusals log by design). Two behaviours as §36 and CommonMark give them: in Chromium a frame stays spent after an open until focus is seen on another element or the window is left and returned to (the opened tab does this); and a one-line `<svg>…</svg>` (or `math`, `canvas`) is inline HTML, not a block, so it is drawn as text; an agent starts a block with its open tag alone on a line, or with a `<div>`.

### §37 · The human attaches (M7)

    src/shared/attached-files/host.ts        + AttachedStageHost { stage(file: Blob): Promise<{ ok: true; file: { id; kind; bytes } } | { ok: false; why: 'kind' | 'too-large' | 'full' | 'failed'; message: string }> }
    R/attached-files/Attaching.tsx           neutral: the button, the paste, the tiles with Remove and their states (K38); props { files, onAdd(file: Blob, name), onRemove(id), words }
    src/shared/attached-files/names.ts       nameFor(given: string | null, kind, taken: string[]): string
                                             the picked file's name held to Y5, a pasted one `pasted-<n>.<ext>`, made distinct among `taken`
    R/task-board/memory.ts                   a task's draft gains `files: BoardFile[]`; press(…) for done, decline and comment builds its line with `files`
                                             where the draft holds some; `answered`: a key in `fileMissing` clears the draft's files, keeps the note, and
                                             sets the card's note K39; an applied act clears both
    R/task-board/TaskCard.tsx                Attaching under the note field where host.stage exists and `canAttach` (host.takesFiles) is true
    R/task-board/host.ts                     TaskBoardHost extends Partial<AttachedStageHost>
    apps/sheet-page/src/board/host.ts        stage: POST /api/tasks/files, one at a time (the route answers a second `busy`, J1 b); a `busy` waits and is sent again
    R/task-board-app/host.ts                 stage: taskBoard.stage begin, append in pieces of ATTACHED_PAGE_BYTES, commit; drop on a failure

A file is checked on the surface before it is sent: `kindOfBytes` of its head, and its size against `boundOf`. A new line with files goes out only while `takesFiles` is true. One already sent and not answered is sent again as it was (B2's P11) only while `takesFiles` is true, and is held, pending and unsent, while it is not (Y35); the host is where that is decided, so no caller can send one past it. A pressed act waits for stagings still running.

## The acceptance, by clause

The composite's acceptance for this child, a clause a sentence, with the milestone whose proof covers it.

| | clause | proven in |
|---|---|---|
| Z.a | `--attach` on `assign`, `revise` and `comment` copies a file of the seven kinds into the store under its bounds, and refuses any other with nothing changed; `revise` replaces by name and `--detach` removes | M1 |
| Z.b | `sminos task stage` copies and answers the id, and `sminos task file` prints a held file's bytes; a `done`, a `decline` and a human's `comment` naming staged files keep them on their outcome, once by the key; a human's comment with a file and no words is applied, its stored text marked as not theirs; a missing file is `file-missing`; a line with no files is byte for byte the line it was | M1 |
| Z.c | The readers give every task, comment and outcome its files, and `sminos task show` prints each with its path | M1 |
| Z.d | An act with files is told in the third form, for the asker, a successor, a subagent's thread and a running subagent; any other act, and every outcome made before version 7, as before; the start line and the ended line unchanged | M1 |
| Z.e | The hourly duty removes a file that no task names once it is a day old, and no other | M1 |
| Z.f | What agents are told gains §31's definitions and nothing else | M1 |
| Z.g | On both surfaces a file is drawn where the body names it, an unplaced one after the body, a comment's and an act's under its text; an image opens at full size and a video plays in place; a file that cannot be shown is said by its name | M5, M8 |
| Z.h | A block of HTML is drawn in a frame, sized to its content, in the board's colors, where its script runs and reaches the network | M6, M8 |
| Z.i | The seal: the frame's document is of an opaque origin and is served only under the policy that makes it so; from it the board's document, the page's credential, the page server's routes and the app's bridge answer nothing; it moves no page and submits no form; a web link pressed in it opens in the browser as an ordinary page with no opener, and a link of any other kind opens nothing | M3, M4, M6, M8 |
| Z.j | A tag in a sentence draws as text-level HTML from the list, and nothing in it runs or loads | M6 |
| Z.k | The human pastes or picks a file under a card's three acts, only where, on the present connection, the door's version was read and the service said it takes files; it is staged before the press and carried by the act; a file past its bound or of another kind is refused on the card; an act with files whose answer was lost is held, not replayed, while the connection does not take files | M7, M8 |
| Z.l | Over a sminos older than version 7, and through a daemon of before this child, both surfaces work as before, a store a newer sminos has written among the cases | M2, M5, M7, M8 |
| Z.m | The wire's change is additive | M2 |
| Z.n | The four neutral parts import nothing of the board, sit outside its directories and the sheet's, and are named for what they are | M3 to M7 |
| Z.o | The owner has seen pictures of the built files, frames and attaching before the last landing | M8 |
| A14 | the composite's Parent-Level Acceptance, on the page and on the app | M8 |

## Plan of Work

Eight milestones in three landings. M1 is sminos's and waits on nothing. M2 pins what M1 published and carries it through MAWS's model, service and wire. M3 and M4 give each surface what serves a file and a frame, in the trees of two other holders, and draw nothing. M5 draws files, M6 HTML, M7 the attaching, in that order, since each edits the card. M8 is the look and the real door.

### M1 — sminos and `task`: files, `--attach`, staging, a line's files, the readers, the third form, the words; the set at version 7

**At its end.** `task assign-human … --attach console.png --attach run.mp4` assigns a task whose files are copies in the store; `task revise` replaces or detaches one; `task comment --attach` carries one. From a terminal that is no session, `sminos task done t7 --attach proof.mov` completes the task with a file, and the same act arrives as a line of `sminos task act` naming a file `sminos task stage` copied. `sminos task show` prints every file with its path, and `sminos task file` its bytes. A comment by the human may be a file and no words. The asker of an act with files is told a file came. A removed task's files are gone within the hour, and a staged file nobody named within a day and an hour. `sminos/types/tasks/` is at version 7 with a new digest. `task --help` and the skill say what §31 says.

**Touches.** `S/sminos_task_files.py` (new), `S/sminos_tasks.py`, `S/sminos.py` (the usage text), `S/CLAUDE.md` and `sminos/README.md` where they describe the board's verbs, the store or the notice; `T/tasks-contract.gen.py` and the set it writes; `T/test_tasks.py`, `T/test_tasks_telling.py`, `T/test_tasks_contract.py`, a new `T/test_task_files.py`, `T/task_standin.py` if the new members reach it; `task/cli/human_help.txt`, `task/skills/human-tasks/SKILL.md`, `task/tests/test_human.py`, `task/cli/human.py`'s docstring if its count of lines is restated; `docs/doperpowers/plans/2026-11-27-task-board-b5-words.md`; B5's harness where it samples a notice or the help; both plugins' manifests through the bump script.

**Interfaces.** Exposes §29, §30 and §31: the set at version 7 is what M2 pins.

**Decisions.** Y1 to Y17. A copy is read once into memory, hashed and held to its bound as it is read, so a file past the bound is refused without being read whole. `stage` and `--attach` share one function. The sweep is a step of its own after `hourly()`'s (Y7), `hourly()` no longer returns before it where there is no store, and a sweep that cannot have the lock is left to the next hour; a problem unlinking is one line of its answer. `history` and `show_text` print the files. A sminos older than version 7 that revises, comments on or completes a task keeps its `files` (the facts above), and one test holds an older writer's step to that with a store written by hand. The generator's fixtures are written by hand; a fixture's files, under its homes and under its `src/`, are bytes in the generator's source, and an id in an `after` is the SHA-256 the generator computes of them, as it computes a line's digest. `T/test_tasks_contract.py`'s replay runs the real commands in the fixture's `cwd` with its `stdinFile`, and compares `tasks/files/` by name and by byte, before the set is published: a set whose replay compared the state alone would publish file fixtures no command was ever held to.

**Does not touch.** `told_of`, `_notice`'s table of when a notice is sent, `send`'s order, the start line, the ended line, the fork's sentence. The store's `version`. `keeps` (D7). The tasks' mod and the terminal's line. The start guide's line and the skill's description. `sminos task list`'s rows.

**Proves.** Z.a to Z.f. Behaviours its tests pin, one line each:

- Each of the seven kinds is taken by its signature under a name that says otherwise, and refused under its own name with other bytes; an HEIC, an SVG, a PDF and an empty file are refused; a file of exactly its bound is taken and one byte more refused, by reading no more than the bound and one.
- The same bytes attached twice are one file in the store, and each task's record keeps its own name; a file's mode is 0600 and its directory's 0700.
- An assign with files writes their records and nothing where there are none; with a bad file it makes no task and prints no id; the 21st file, a repeated name and a name that breaks Y5 are refused with the exits §29 gives.
- A revise that attaches under a held name replaces that record and no other, one that detaches removes it, and each alone moves the revision, `agentSeq` and `updatedAt`; `--detach` of an unknown name is exit 3 and changes nothing.
- An agent's comment with a file keeps it on the comment; the reader gives it there and gives a human's comment the files of its outcome.
- `stage` from a path and from standard input answer the same id; staging bytes the store holds moves that file's modification time; a staging past 2 GiB of held files is exit 3 and names what is held.
- A `done`, a `decline` and a `comment` line with staged files are applied, the files on the outcome with kinds and sizes read from the copies, `form` 3; the same line again answers the first verdict; another line under the key is `key-reused`.
- `file-missing`: nothing of the task changes, the verdict is kept, and after the file is staged again the same line still answers `file-missing` while a new key applies.
- A line of each act with no `files` has the digest it had under version 6, and its outcome's `form` is 2.
- **A comment with a file and no words** (Y13): the line is applied; the comment's entry holds `(1 file)` and `wordless`, its outcome an empty text, three files `(3 files)`; `show` prints the comment with its files and no quoted words; its notice is §30's fifth example, with no quotation in it, to the asker and to a running subagent alike. A reader of version 6 over that store prints a comment whose text is 1 to 10,000 characters. A `comment` line with an empty text and no files, and a `decline` with an empty text and files, each refuse the whole call, exit 2. The human's `sminos task comment t7 --attach F` with no text is that act; an agent's `comment --attach` with no text is a usage error.
- Each line of `examples/invalid.json` refuses the whole call with exit 2 and fails the line's schema, the four new ones among them.
- `sminos task done --attach` with no session stages and applies in one command, and with a file that is refused applies nothing; `comment --attach` in a session is the agent's.
- **The form follows the outcome** (Y16): §30's four texts word for word, for the three kinds and the three clauses; an outcome with `form` 3 and no readable files is told in the second form; one with `form` 2, or none, exactly as before this child, byte for byte; the bridge's message to a subagent in the outcome's form; the start line and the ended line byte for byte what they were.
- **The sweep** (Y7): with the clock moved, a file named by an open task, by a closed task still kept, by a comment and by an outcome each stay; a file named by nothing and a day old goes, and one younger stays; a task removed by the same call of the duty takes its files, and a file a second task names stays; a temporary file a day old goes; the store's `seq` does not move for a sweep alone.
- **The sweep reads what is written.** With the store's replace made to fail in the step that prunes a task, the task is still in the store and every file it names is still there after the duty returns. With no `state.json` at all, a staged copy a day old goes and a younger one stays, and no store is made.
- **A staging and the sweep never cross** (Y6). Over a home that holds the same bytes two days old and named by nothing: with a seam that runs the sweep after a staging's copy and before its publish, the staging answers its id and the file is there when both have returned; run after the publish, the sweep leaves it. A publish waits for the store's lock while a sweep holds it, and a sweep while a publish does.
- Every reader prints `set` 7 and `files` on every task, comment and outcome, on an empty board too.
- `sminos task file` prints a held file's bytes and nothing else, and exits 3 for an id the store does not hold.
- **Beneath descriptors** (Y19). With a seam that runs between the opening of `files` and the opening of the file, a test replaces `tasks/files` by a link to another directory that holds other bytes under the same name: `file` prints the original bytes or fails, and never the other directory's. The same seam in a staging's publish and in the sweep: nothing is written into the other directory and nothing is unlinked from it. A fixed link is not this test; those are three more: `files` a link, the file a link, the file a directory, each refused.
- `task --help`'s first 30 lines hold the human's board's help whole; the help and the skill are §31's text.
- The generator's `--check` holds the committed set, and the contract's test holds the commands to it, each grammar's pattern matching its own examples and no other's.
- **A file fixture is replayed whole.** For the assign, the revise and the `stage` fixtures the replay's home ends with exactly `after/tasks/files/`'s names and bytes; the replay fails where a copy is missing, has another name or other bytes, or where one more file is there; `stage`'s bytes arrive as bytes (a fixture whose `stdinFile` holds bytes that are no UTF-8 is among them).

**Gate.** `ci-gate` on the head, green, before the merge. **Review:** medium (Verification).

### M2 — MAWS: the pin at version 7, the model, the service's file read and staging, the wire

**At its end.** MAWS holds the set at version 7 by its digest and reads a sminos of either side of it. The board's service reads a file's bytes and stages bytes, both through sminos, and says on every read that it does; a line with files reaches the door as the bytes it was given, and a `file-missing` comes back by its key. An app and a daemon one build apart still read each other. Nothing drawn has changed.

**Touches.** `test/fixtures/task-board/` (the set, its provenance); `src/shared/attached-files/kinds.ts` and its test (new); `src/shared/task-board/model.ts`, `lines.ts`, `pin.test.ts` and their tests; `src/services/task-board/files.ts` (new), `service.ts`, `cli.ts`, `register.ts` and their tests; `test/support/fake-sminos-board.mjs` and its test; the eight places of the wire for two commands (B3's list), `src/shared/ipc/wire.ts`, the generated `wire-manifest.json` and `routes.json`, `src/services/command-budgets.ts`; `src/endpoint/by-effect.ts` and `test/endpoint/by-effect.test.ts` (J4's rows and nothing else there); `test/endpoint/task-board-remote.test.ts` (the two commands refused to a remote caller, as the five are).

**Interfaces.** Exposes §32. Consumes §29 and §30 through the pin.

**Decisions.** Y18 to Y23. The set is copied from M1's merge commit by `git archive` into a directory emptied first (Concrete Steps). `file` starts nothing for an id that is not 64 hex, and answers `gone` where the command exits 3, where its bytes are none of the seven kinds, and where they pass their kind's bound. A held copy's and an upload's nameless file live under the daemon's own data directory, never under the sminos home. The rigs' expectation of the notice does not change in this milestone: no act of theirs carries a file yet.

**Does not touch.** Any component or store of the renderer. The page server. Main. The waker and the watch, but for types that follow the model.

**Proves.** Z.m, and Z.l at the model. Its tests pin:

- The digest recomputed over the copy is the provenance's; every example and fixture line of the pin parses under the model; `readLine` takes the pin's lines with files and refuses each line of `examples/invalid.json` and `examples/rejected.json`.
- Every board read and task read this service answers carries `files: true`.
- A snapshot from a sminos of version 6, with no `files` anywhere, parses; one of version 7 keeps them; one from a version 6 reader over a store a version 7 command wrote parses and gives no files.
- `kindOfBytes` over the pin's fixture files answers each one's kind, and null for bytes of none.
- `file` answers a file's pages in order, each with the file's size and kind, from one run of the stand-in's `file`: a second read of the same id within its idle time starts no process, and one after it starts one; `gone` for an id the stand-in holds none of, for bytes whose signature is none of the seven, and for bytes past the bound; an id that is not 64 hex starts nothing. No code of the service opens a path under the sminos home (a test that reads its imports and its calls).
- An upload begun, appended in three pieces and committed reaches the stand-in's standard input as the bytes in order, and the answer is its id; a fifth open upload is refused; one past the bound is refused and dropped; `allowed` answering false at commit starts nothing.
- A line with files handed to `act` reaches the stand-in as the bytes given; a staged `file-missing` answers its key in `fileMissing` and the other lines' verdicts in `verdicts`.
- With the stand-in playing version 6, `stageCommit` answers `old-sminos` and a line with files is refused with the store's bytes unmoved.
- Every door step of the pin at version 7 replays through the stand-in to the pin's `stdout` and `after`, the files under `after` among them.
- The wire's test classes the change as additive, the cross-build suite passes with either side a build older, and a remote caller is refused the two commands.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page`. On the mini, through CI-opt: `e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:cross-build`.

### M3 — MAWS: the page server: the board's file routes, and the frame host

**At its end.** A paired browser can fetch a board file's bytes and post a file to be staged; it can mint a ticket for a document and frame it from `sealed-frame.localhost`. No page uses any of it yet.

**Touches.** `src/shared/sealed-frame/policy.ts`, `local-address.ts` and their tests (new); `src/mawsd/sheet-page/checks.ts`, `headers.ts`, `handler.ts`, `frames.ts` (new), `board-routes.ts`, `board-access.ts` if the service's new members pass through it, and their tests; `apps/sheet-page/e2e/` for one spec of the frame host (new). Every file under `src/mawsd/sheet-page/` here but `board-routes.ts` is the holder's: built after J1 to J3 are answered, and read by the holder before B7a is handed over.

**Interfaces.** Exposes §33. Consumes §32's `file` and `stageBytes`.

**Decisions.** Y24, Y25, Y27. `FRAME_HEADERS` are written by the frame route's own code and by nothing else; the handler's general path, which adds the standing headers to every answer, never answers a ticket. The Host decides before the path does: no path under the frame host reaches a route of the page's, and no path under the page's host reaches a ticket. The stage route hands the service the body as it arrived and reads no `Content-Type`: the kind is the bytes'.

**Does not touch.** The sheet's routes and their behaviour. The pairing. `serve.ts`'s run path beyond what a second host needs. The page's bundle.

**Proves.** Z.i for the page, and Z.n for the frame host. Its tests pin:

- Each of the three checks' refusals holds for the three new routes of the page's host as B2's document lists them for the board's: no credential 401, another's Origin 403, the wrong method 405, the board off for the two file routes.
- A file route answers the bytes under the kind the service read; `gone` is 404; the stage route passes a body of the bound and refuses one byte more with 413, starting nothing.
- **The frame host.** A ticket's answer carries exactly `FRAME_HEADERS`, the policy first among them, with no `X-Frame-Options` and none of the page's policy; a second GET answers the same; an unknown ticket, any other path and any other method are 404. A request with the frame host's Host for `/`, `/api/tasks`, `/api/pair` and `/live` is 404, and one with the page's Host for `/<ticket>` is not the document. After the credential that minted it is unpaired, a ticket is 404. The 65th ticket of a credential drops its first.
- A document one byte past `SEALED_DOCUMENT_MAX` is 413 and mints nothing.
- **The stage route's body** (J1 b, c): a `Content-Length` one past `VIDEO_MAX` is 413 with no byte of the body read and the service not asked; a chunked body one past is 413 as it reaches the bound; a second body of the same credential while the first is still being read is 429 `busy`, and once the first is answered a third is taken; a `VIDEO_MAX` body sent over loopback at the rig's own pace is answered 200 under the page server's deadlines, and its time is recorded in the milestone's evidence.
- A file route's `Content-Type` is the kind the service read, whatever the request's `Accept` and whatever name the file was attached under (J1 a).
- **In a browser, embedded** (the new spec, over the stand-in): the paired board page frames a minted document whose script writes into its own body what it could reach. The spec reads the frame and finds the real board kept from it: `parent.document` and `top.location` refused, a form's submit doing nothing, a fetch of `/api/tasks` on the page's origin failing, a fetch of the rig's server over `https` under a name the rig maps to it succeeding, and a fetch of the same server over plain `http` refused by the policy (the owner's https-only ruling). A `window.open` the frame's script calls opens nothing. A link pressed in the frame moves no page and posts its address to the parent once, from the frame's own window; the spec's listener on the parent page, standing for the frame component M6 builds, finds `navigator.userActivation.isActive` true and the frame's element `document.activeElement` when the press's post arrives, and false for a post the frame's script makes with no press; a post the frame's script makes just after a press on the parent page outside the frame finds the frame's element not the active one, and the listener's check (the four of Y27) opens nothing; and a `window.open(href, '_blank', 'noopener,noreferrer')` it makes on the press's post opens a tab whose `opener` is null, whose origin is the address's own and not opaque, and whose storage works.
- **In a browser, alone.** The same address is opened as a tab of its own, where no `iframe` and no `sandbox` attribute stand around it and `parent` and `top` are the document itself, so the embedded checks say nothing. What is read there is what the response alone enforces: `self.origin` is `null`; `localStorage`, `sessionStorage` and `document.cookie` are refused; a value the spec stored in the page's origin beforehand, standing for the pairing credential, cannot be read; and a fetch of `/api/tasks` fails. That is the proof that the seal is the response's and not the frame's attribute. What the response alone does not stop, and the seal does not claim for a ticket opened alone: the document can navigate its own tab, to any address, plain `http` and local ones among them, since `sandbox` without top-navigation tokens bars moving an ancestor but not the document's own context, and no parent's `frame-src` stands around it. Embedded, which is how the board draws a frame, the parent's `frame-src` on the page and main's navigation guard in the app refuse such a navigation. A ticket's address is held by the board's page alone, and a frame can open no window, so a ticket is opened alone only by someone who copies its address; the opacity, the storage refusals and the subresource policy are the standalone guarantee (the M3 review, 2026-12-03; for the composite's D9).

- **Chrome and Safari on macOS** (J2 b): on the mini, through CI-opt, the paired page in Google Chrome and in Safari frames a minted document from `sealed-frame.localhost:<port>`, which loads and reports its height; and in each, a link pressed in the frame leaves the parent's `navigator.userActivation.isActive` true when its post arrives, or it does not, which is recorded per browser and decides K42 (Y27). Playwright's WebKit is not Safari: the Safari run drives Safari itself through `safaridriver` (enabled on the mini, headed only, so it needs the mini's GUI session in a quiet slot CI-opt arranges), and Chrome through Playwright's `chrome` channel, which drives the installed Google Chrome with a temporary profile (the mini has no `chromedriver`). The executor hands the composite's writer the head's sha and the exact command, and CI-opt runs it as a host-only line of its queue.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page`. On the mini, through CI-opt: the Chrome and Safari load above.

### M4 — MAWS: main: a token for a sealed frame, its network, media from memory

**At its end.** A page of the app can hand main a document and frame it at a token's address, where its script runs and reaches the network and nothing of the app; the app can play a video from an object URL. No page uses either yet.

**Touches.** `src/shared/ipc/schema/layout.ts` and its test; `src/main/file-frames/index.ts`, `tokens.ts`, `source.ts` and their tests; `src/render/policies.ts`, `store-serving.ts` and their tests; `src/main/artifacts/index.ts` and `src/main/app.ts` (one argument each, J6); `src/main/csp.ts` and its test; `e2e/lane-a.spec.ts` (one case, through the e2e's harness page). All but the e2e are other holders': built after J5 to J7 are answered, and read by them before the hand-over.

**Interfaces.** Exposes §34. Consumes `SEALED_FRAME_POLICY` (§33).

**Decisions.** Y26. The sealed token is one more kind of what the tokens' table already holds, not a second table. What the request filter needs to know of a host (sealed or not) is asked of the tokens, where `ownerOf` already is, and reaches it by the two handoffs `ownerOf` takes (§34): the tokens make it, `app.ts` hands it to `installStorePolicies`, and that hands it to `installFramePolicies`. None of the three files is B7's, and all are in J6. The policy main serves with is the shared constant; `frame-ancestors` is not added in the app, where the owner's check does that work.

**Does not touch.** A file token's behaviour, the PDF viewer's allowances, the navigation, download and permission guards, the capture partition. The renderer's board.

**Proves.** Z.i for the app. Its tests pin:

- `layout.sealedFrame` answers a token whose one address serves the document byte for byte as `text/html; charset=utf-8` under `SEALED_FRAME_POLICY`; a document past the bound is refused; the 33rd token of a page is refused as any is; release and the page's end drop it.
- `sealedOf` is true for a held sealed token's host and false for a file token's, a released one's, an artifact's id and any other string; `installStorePolicies` installs it on both partitions.
- `shouldCancelRequest`: from beneath a sealed token's frame an `https:` and a `ws:` request pass and a `file:`, a `maws-artifact:` of another token and a `chrome:` request are cancelled; from beneath a file token's frame every network request is cancelled as today; a sealed frame beneath a file frame is judged as the file frame.
- A sealed frame's navigation, download and permission request are refused, as a store frame's are.
- **Public only** (J6's first): `isLocalAddress`, over `LOCAL_ADDRESS_CASES`, is true for each range and name the condition lists, at its edges (`172.15.255.255` false and `172.16.0.0` true; `100.63.255.255` false and `100.64.0.0` true), for `::ffff:127.0.0.1`, for `LOCALHOST.` and `a.b.localhost`, and false for a public address and a public name; from beneath a sealed frame a request to each is cancelled and one to a public name passes.
- **The frames that were there are as they were.** `e2e/deliverables.spec.ts`, the existing isolation suite of the artifact and file frames in a real Electron, passes with no edit: this milestone changes the request filter and the tokens' table those frames run under, and a new test that a sealed frame reaches the network says nothing of whether an old frame now does.
- **Out of process, first** (J6's third): before the rest of this milestone is built, a sealed token's frame running a busy loop on the harness page leaves the app's own interface answering (an input's round trip and an animation frame of the app's page within their usual time), and the frame's process is not the page's. If it is the page's, the executor stops and reports ("The answers", J6).
- **In the app** (`e2e:lane-a`): the harness page frames a document as M3's embedded case does; the report read from the frame shows `parent.document` refused, no preload global of the app's defined, a fetch of the rig's loopback server by its address refused, a fetch over `https` of a public-looking name the rig maps to that server (`--host-resolver-rules`) succeeding, and the same name over plain `http` refused by the policy; a `window.open` the frame's script calls makes no window of the app's and leaves the e2e's seam log of openings as it was. **A press crosses the process boundary** (the composite's writer, 2026-12-02): with the frame out of process, a real press (an input event the harness sends, not a script's `click()`) on a link inside the frame posts its address, and the harness page's listener, standing for the frame component M6 builds, finds `navigator.userActivation.isActive` true and opens it through the app's open-link path, one opening in the seam log; a post the frame's script makes with no press finds it false and opens nothing; a post timed just after a press on the harness page outside the frame opens nothing (the frame's element is not the active one); and two posts after one press in the frame open one. If the press's activation does not reach the page's renderer, the executor stops and reports before building any fallback, as for the out-of-process witness. A `<video>` whose source is an object URL plays on the harness page.

Where the e2e harness runs the app with `--host-resolver-rules`, the switch maps that one name and nothing else, so no other case of the suite moves.

**Gate.** Hosted: `static,unit,probes`. On the mini: `e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:deliverables`. **Landing B7a's head**: hosted `static,unit,probes,e2e:sheet-page,e2e:desk-web`; on the mini `e2e:lane-a`, `e2e:supervisor-daemon`, `e2e:cross-build`, `e2e:deliverables`. **Review:** high.

### M5 — MAWS: files drawn

**At its end.** On the page and in the app, a card draws a task's pictures where its body names them and its other files after the body; a comment's and an act's files stand under its words; a picture opens at full size and a video plays in its place.

**Touches.** `src/shared/attached-files/host.ts`; `R/attached-files/` (new) and its tests; `src/shared/task-board/body.ts` and its test (new); `R/task-board/body-ink.ts` (new), `TaskMarkdown.tsx`, `TaskCard.tsx`, `host.ts`, `words.ts`, `copy.ts`, `index.ts` and their tests; `apps/sheet-page/src/board/host.ts`, `store.ts`, `BoardView.tsx`; `R/task-board-app/host.ts`, `R/stores/task-board.ts`; `R/transcript/view/markdown/Markdown.tsx` and its test (J8's `image`); the ESLint block for `R/task-board/**`; `apps/sheet-page/e2e/board-drawn.spec.ts`; `e2e/lane-a.spec.ts`; `apps/desk-web/src/task-board-import.test.tsx` if the components' props reach it; test fixtures: a small PNG and a WebM and an MP4 of a second each, a few kilobytes, committed with their provenance.

**Interfaces.** Exposes §35. Consumes §32.

**Decisions.** Y8, Y10, Y18, Y23, Y29, Y31; K29 to K34. An object URL belongs to the card that asked for it and is released when that card leaves: the placed picture, its tile and its full size share one, and a card opened again reads its files again. Kept for the board's life, the first draft's, every picture and every recording looked at stays in memory, and ten 64 MiB recordings are 640 MiB. A cache with a budget of bytes was the other way, and is more than a re-read on the same machine is worth. The page keeps no file's bytes in the browser's storage (B2's P11). The browser suites play the WebM fixture and an Electron group the MP4 (the facts above).

**Does not touch.** The door, the service, the wire. HTML: a body's tags are text until M6. The acts on a card.

**Proves.** Z.g, Z.n for the file component, and Z.l for drawing. In `body.ts`'s tests: `fileOfImage` for a bare name, a path ending in the name, a percent-encoded name, a name with a space in angle brackets, a web address, a `data:` address and a name of no file; `readBody` over trees parsed from bodies that place none, some, all and one twice, an image inside a list item and a table cell, and one written inside a code span, which is no image and places nothing; in each, every file is named by a mark or is in `unplaced`, and never both or neither. In the component's test, the row after the body holds exactly the reading's `unplaced` for each of those bodies. In the browser suite over the stand-in, and in `e2e:lane-a`:

- A body whose list holds a picture between two items draws it there, inside the list, at its size; the same file named in a paragraph draws there too; a second file the body does not name stands under "Attached" with its name.
- An image that names no file of the task is drawn as it is before this child.
- A press on a picture opens it at full size; Escape closes it and focus returns to the picture.
- A video tile pressed reads the file and plays; no request for its bytes is made before the press.
- A card left for another has every object URL it made revoked, and its video's request, if still running, ended; the first card opened again asks for its picture again.
- A comment by an agent with a picture, and a done with one, each draw their row under their words.
- A file whose bytes the stand-in has removed draws K34 with its name.
- With the stand-in playing version 6 over a store whose tasks carry files: no file is drawn, the body's image is drawn as it is before this child, and no request for a file is made.
- **A daemon of before this child** (Y23): the app's store fed board reads that carry `set` 7 and no `files: true`, as such a daemon answers them, draws no file and calls `taskBoard.file` never. (`e2e:cross-build` has no Task Board scene; this unit proof carries the line, as M5 found.)
- The neutral directories import nothing under `task-board`, `task-board-app` or `sheet` (a lint rule, and a test that reads the imports).

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page,e2e:desk-web`. On the mini: `e2e:lane-a`.

### M6 — MAWS: HTML drawn

**At its end.** A block of HTML in a body runs in a frame on the card, on the page and in the app, as tall as its content and in the board's colors; a `<span style="color: …">` in a sentence is colored text. Everything else an agent wrote in angle brackets is its text, as before.

**Touches.** `src/shared/sealed-frame/document.ts`, `host.ts` and their tests (new); `R/sealed-frame/` (new) and its tests; `src/shared/task-board/body.ts` and its test; `R/task-board/body-ink.ts`, `TaskMarkdown.tsx`, `host.ts`, `copy.ts` and their tests; `apps/sheet-page/src/board/host.ts`; `R/task-board-app/host.ts`; `R/transcript/view/markdown/Markdown.tsx`, `sanitize.ts` and their tests (J8's `html`); `apps/sheet-page/e2e/board-drawn.spec.ts`; `e2e/lane-a.spec.ts`.

**Interfaces.** Exposes §36. Consumes §33 and §34.

**Decisions.** Y24, Y27 to Y31; K35 to K37. A caller that omits `html` gets today's parser: the transcript's own suite passes unedited, and that is what makes J8 safe for its holder. With it, a block the reading does not take is given back to Markdown (Y28), so that on the board, too, the transcript's cases of a tag alone on a line read as they do in the transcript. The frame's `sandbox` attribute repeats what the policy says, so a frame is sandboxed before its response arrives.

**Does not touch.** The transcript's drawing for any caller but the board. The servers M3 and M4 built. Comments, which stay plain text.

**Proves.** Z.h, Z.i from the card, Z.j, Z.n for the frame component. In the shared tests, `body.ts`'s and the frame's: `opensFrame` for a `<div>`, a `<table>`, a `<script>`, an `<svg>`, a closing tag, a comment, a declaration, `<your-token>` and `<x-thing>`; `inlineStyle` keeps the five properties and drops `position`, `background: url(…)`, an `expression(…)`, a value past 64 characters and a property written twice with a bad second value; `sealedDocument` holds the block byte for byte and writes no variable whose value breaks its form; `readHeight` takes the frame's own message and refuses another `n`, a height that is no number and a message of another shape, and holds a height to its bounds. In the browser suite over the stand-in, and in `e2e:lane-a`:

- A body with one block holding a script draws one frame; the script's writing is in the frame, and within two seconds the frame is as tall as its content; a script that grows the content grows the frame, to 1,200 px and no further.
- The frame's text has the board's color and font, and `var(--accent)` in the block resolves to the board's accent; with the theme changed the frame is made again in the new colors.
- **The seal, from the card.** A block whose script reports what it could reach shows, on each surface, what M3's and M4's specs show; the board's own document holds no element, attribute or script of the block's; a web link in the block, pressed, opens in the browser (a new tab from the page; from the app one opening in the seam log and no window) and moves neither the frame nor the board; a `mailto:` link and a link to a local address (`http://localhost:…`, a `.ts.net` name) pressed open nothing; a post of an address the block's script makes with no press opens nothing.
- **The frame's messages** (the frame component's tests): a message whose `source` is another window, a second frame's among them, is dropped; a message of any shape but the two is dropped silently; an `open` whose address is no URL, or whose `href` is not `http(s)`, or is local by `LOCAL_ADDRESS_CASES`, or arrives with no live activation, or while the frame's element is not the active one (a press on the note field just before), or a second time after one press with no focus seen to leave and return, calls no `host.open`; one that passes calls it once with the parsed `href`. Where K42 is built, the same in Safari draws the bar and a press on Open calls `host.open`.
- A block inside a list item is a frame where it stands.
- `<your-token>` on a line of its own, an HTML comment and `<x-thing>…</x-thing>` are drawn as their text. A block with a blank line in it is a frame to the blank line, and what follows is Markdown.
- **A block the board does not take keeps its Markdown** (Y28). The transcript's own strings, as a board's body: `<to-human>`, a line `One paragraph with **bold**` and `</to-human>` draw both tags as text and a bold; `<to-human>`, `Para1`, a blank line, `Para2`, `</to-human>` draw both paragraphs and both tags. And `<your-token>` followed directly by a list item and by `![the console](console.png)` draws the tag as text, the item as a list, and the picture placed, with the file absent from the row after the body.
- `R/transcript/view/markdown/sanitize.test.tsx` and the transcript's other Markdown suites pass with no edit.
- `Text with <span style="color: #c00; position: fixed">red</span> and <b>bold</b>` draws a span whose only style is the color, and a bold; `<span onclick="…">`, `<img src=…>` and `<a href=…>` in a sentence are their text, and the page made no request for the image.
- A body with 13 blocks draws 12 frames and the last as K37.
- **Off screen** (Y31, J6's third): a frame scrolled well out of view is unmounted and its token or ticket released; scrolled back, it is made again and reports its height.
- A host with no `frame` draws every block as K37.
- A frame whose address answers 404 (its ticket dropped) is minted again once and then reports; one whose host never serves it is drawn as K37 after its second wait, and at no point is an `iframe` given `srcdoc` or a `blob:` or `data:` address (Y30).

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page,e2e:desk-web`. On the mini: `e2e:lane-a`.

### M7 — MAWS: the human attaches

**At its end.** Under an open card's note the owner pastes a screenshot or picks a picture or a video, sees it staged, and sends it with a comment, a done or a decline, on the page and in the app. What the door refused is said on the card.

**Touches.** `src/shared/attached-files/host.ts`, `names.ts` and its test; `R/attached-files/Attaching.tsx` and its test; `R/task-board/memory.ts`, `TaskCard.tsx`, `TaskBoard.tsx`, `host.ts`, `copy.ts` and their tests; `apps/sheet-page/src/board/host.ts`, `store.ts`; `R/task-board-app/host.ts`, `R/stores/task-board.ts` and their tests; `apps/sheet-page/e2e/board-drawn.spec.ts`; `e2e/lane-a.spec.ts`.

**Interfaces.** Exposes §37. Consumes §32 and §33.

**Decisions.** Y13, Y32, Y35; K38 to K41. `takesFiles` is answered as `takesReopen` is, from the stores' own marks. A draft's files are held with the note in the memory B2 built, and nowhere in the browser's storage. A staging in flight when the card changes task stays that draft's.

**Does not touch.** The reopen, the view, the toolbar. The service and the wire. The closed card.

**Proves.** Z.k, and Z.l for attaching. In `memory.ts`'s tests: `press` builds each of the three lines with the draft's files in their order and none where the draft has none, the latter byte for byte the line of before; `answered` for `fileMissing` and for applied; `again` returns the same line. In the browser suite over the stand-in, and in `e2e:lane-a`:

- A picture picked under a card is staged at once: the stand-in's `stage` received its bytes, and the tile shows its name. Comment with words then hands the door one `comment` line naming that id and name, and within two seconds the comment and its picture are in the card's history.
- A picture pasted into the note field is attached as `pasted-1.png`.
- A done with a video picked and no note is applied; the stand-in's store holds the file on the outcome, and its `form` is 3.
- With a file staged and no words, Comment can be pressed: the door is handed a `comment` line whose text is empty and whose `files` name it, and the card's history then shows the picture with no text beside it. With no file and no words Comment cannot be pressed, as before.
- A text file, and a picture one byte past 16 MiB, each show their sentence on the tile, and no byte of either was sent.
- A done staged to answer `file-missing` draws K39, the tiles gone and the note kept.
- An act the stand-in was told to fail is offered again and its second line is byte for byte the first, its `files` among it.
- **A lost answer across an older door** (Y35). A comment with a file is applied by the stand-in at 7 and its answer dropped. The daemon is restarted with the stand-in at 6: the card draws K41, no request carries the line or any line for that card, and the pending key is still held. Restarted at 7 and read again: the same bytes go out once, the door answers the first verdict, `applied`, the card clears, and the task holds exactly one comment. At no point did a line under that key go out without its `files`.
- **Both must take files** (Y23): with the stand-in at 6 no Attach is drawn and a paste attaches nothing; moved to 7 and read again on a new connection, it is offered. With reads that carry `set` 7 and no `files: true` (a daemon of before this child over a version 7 sminos), no Attach is drawn, a paste attaches nothing, and neither `taskBoard.stage` nor a line with files is sent (in the app store's unit tests: `e2e:cross-build` has no Task Board scene, as M5 found).
- In the app a 3 MiB file is staged in pieces, and the stand-in's `stage` received them as one in order.

**Gate.** Hosted: `static,unit,probes,e2e:sheet-page,e2e:desk-web`. On the mini: `e2e:lane-a`.

### M8 — MAWS: the pictures, the owner's look, the real door; the acceptance

**At its end.** The owner has seen the built files, frames and attaching on both surfaces, and what they asked to change is changed. The built page and the built app have each drawn files an installed sminos copied, and staged files through it, on the Mac runner. The composite's A14 is seen on both.

**Touches.** `apps/sheet-page/e2e/board-drawn.spec.ts` and `e2e/lane-a.spec.ts` (the pictures, as test output); the page's rig and the app's (the files B6's M6 names), each gaining this child's steps in its dry mode; MAWS's `docs/tech-debt-tracker.md` (the limits accepted); this document's Progress and Outcomes.

**Decisions.** Y33, Y34. The pictures are of both surfaces, each wide and narrow, in the light theme and, for the frame, the dark one: a body with a picture between two steps, a frame and a colored word; the row of unplaced files; a picture at full size; a video tile and the video playing; a comment and a done with files; the note field with a staged picture and one refused; K34's and K37's tiles. They are kept outside both repositories and handed to the composite's writer, who asks the owner. What the owner asks changed is changed where it lives, the pictures taken again, and B7b is not handed to the architect before the owner has said the pictures stand. Each rig runs the sminos and `task` plugins as installed, whatever release is current (the composite's writer, 2026-12-02: the real-door run proves the board against the sminos the owner runs, and the marketplace serves the current version alone). It refuses to go on unless `sminos task list --json` gives `"set":7` and the installed set's `MANIFEST.json` digest equals the pin's, and it records the versions it ran. For the run's one step over an older sminos, the rig takes the last sminos release before M1's (1.73.0, the set at version 6) from that release's commit by `git archive` and runs its `sminos` by path, which needs nothing of the marketplace. The rig's asker is a member of the scratch project as B6's M6 makes it, and no act of the rig's asks for a wake, so no session is started.

**Does not touch.** Anything a milestone before it built, but for a fault the pictures or a run find, fixed where it lives and reported.

**Proves.** Z.g, Z.h and Z.k on the built page and the built app against the real command; Z.a's three refusals against the released command; Z.l with a real older sminos reading a store the released one wrote; Z.o; A14. The steps are Concrete Steps'.

**Gate.** **Landing B7b's head**: hosted `static,unit,probes,e2e:sheet-page,e2e:desk-web`; on the mini `e2e:lane-a`; and on the Mac runner, through CI-opt's gate tool, the dry runs of `e2e:board-live` and `e2e:board-app-live`, each green on the same head. **Review:** high.

## Concrete Steps

A gate tests the committed head. Nothing here builds or runs MAWS on the owner's MacBook. The transcripts are what the milestones' tests pin; the executor corrects this section to what was built.

**M1, in this repository**, from a worktree's root.

    python3 -B sminos/tests/tasks-contract.gen.py            # writes sminos/types/tasks/ at version 7
    python3 -B sminos/tests/tasks-contract.gen.py --check    # tasks-contract: <n> cases, digest <sha256>
    scripts/bump-version.sh --plugin sminos <new-version>    # the next minor above main's
    scripts/bump-version.sh --plugin task <new-version>
    scripts/bump-version.sh --since origin/main --plugin sminos && scripts/bump-version.sh --since origin/main --plugin task
    ci-gate                                                  # GREEN <run-url>

**What M1's commands answer**, over a scratch `SMINOS_HOME`, with `console.png` a PNG and `run.mp4` an MP4 in the directory; a command marked `S` runs with a stand-in session id in its environment (`CLAUDE_CODE_SESSION_ID=5eed0000-0000-4000-8000-000000000001`), the others from a terminal that is no session.

    S  sminos task assign --class needed --title "Rotate the key" --body-file body.md --attach console.png --attach run.mp4
                                                                         t1 needed "Rotate the key"
    S  sminos task assign --class needed --title "x" --attach notes.txt  exit 2: notes.txt is no image or video the board takes (PNG, JPEG, GIF, WebP; MP4, MOV, WebM)
    S  sminos task revise t1 --detach run.mp4                            t1 revision 2
    S  sminos task comment t1 "the page after step 2" --attach console.png      t1 comment 1
       sminos task stage proof.png                                       {"v":1,"set":7,"file":{"id":"<64 hex>","kind":"image/png","bytes":<n>}}
       sminos task done t1@2 --note "rotated" --attach proof.png         {"v":1,"key":"…","act":"done","verdict":"applied","task":"t1","revision":2,"state":"done","outcome":"t1.1","told":"next-start"}
       sminos task show t1 --json                                        {"v":1,"set":7,…,"task":{…,"files":[{"id":"…","name":"console.png","kind":"image/png","bytes":<n>}],"comments":[{…,"files":[{…}]}],"outcomes":[{…,"form":3,"files":[{…,"name":"proof.png",…}]}],…}}
       sminos task show t1                                               … files / console.png  image/png  <size>  <home>/tasks/files/<id>.png … done <time> "rotated" / file  proof.png  image/png  <size>  <home>/tasks/files/<id>.png
       cmp proof.png <the path show printed for it>                      no output: the copy is the bytes
       sminos task file <proof.png's id> | cmp - proof.png               no output
       sminos task comment t1 --attach proof.png        (on a task still open)      applied; show prints the comment with its file and no words; --json: "text":"(1 file)","wordless":true
       ls <home>/tasks/files/                                            two or three files; run.mp4's copy is still there, and is removed by the hourly duty once a day old

**The pin (M2)**, as B6's Concrete Steps give it, with the branch `task-board-b7` and M1's merge commit:

    rm -rf test/fixtures/task-board/set && mkdir -p test/fixtures/task-board/set
    git -C <doperpowers> archive <M1's merge commit> sminos/types/tasks | tar -x --strip-components=3 -C test/fixtures/task-board/set
    # then PROVENANCE.md: the commit, the release that published the set (sminos 1.74.0, task 0.6.0), the set's version 7 and its digest,
    # which pin.test.ts recomputes; and that a rig holds the installed sminos to the set's version and this digest, never to a plugin's version

**MAWS's gates**, from the worktree's root. The Electron groups are asked of CI-opt on the same head.

    scripts/ci-gate.sh "$PWD" --class1a linux --gates static,unit,probes,e2e:sheet-page                  # M2, M3
    scripts/ci-gate.sh "$PWD" --class1a linux --gates static,unit,probes                                 # M4
    scripts/ci-gate.sh "$PWD" --class1a linux --gates static,unit,probes,e2e:sheet-page,e2e:desk-web     # M5 to M7; the heads of B7a and B7b
    CI-opt, on the mini:   e2e:lane-a, e2e:supervisor-daemon, e2e:cross-build      # M2
    CI-opt, on the mini:   e2e:lane-a, e2e:supervisor-daemon, e2e:deliverables     # M4
    CI-opt, on the mini:   e2e:lane-a, e2e:supervisor-daemon, e2e:cross-build, e2e:deliverables      # the head of B7a
    CI-opt, on the mini:   e2e:lane-a                                              # M5 to M7; the head of B7b

**What M3's frame host answers**, as its tests ask it, `P` the page's origin and `F` the frame host's:

    POST P/api/frames  (the credential, Origin P, a document)      200 {"url":"F/<ticket>"}
    GET  F/<ticket>                                                200, the document; Content-Security-Policy: sandbox allow-scripts; … frame-ancestors P
    GET  F/api/tasks      GET F/                                   404
    GET  P/<ticket>                                                not the document
    GET  F/<ticket> after the credential is unpaired               404

**M8, on the Mac runner**, with the tree built from B7b's head. Two dry runs, launched as B6's M6's were: the page's (`--gates e2e:board-live --e2e-script e2e:board-live --e2e-env 'BOARD_LIVE_DRY=1'`) and the app's (the group `e2e:board-app-live` in its dry mode). In each, the daemon is the rig's private `mawsd` over its scratch homes with the installed plugin's `sminos`, `S` is the session id the rig made a member of the scratch project, and the rig serves one address on loopback that answers `ok` to any origin. Each step asserts what the store, the command and the surface show, and leaves one picture or text file as evidence.

The page:

1. The installed sminos gives `"set":7` and its set's `MANIFEST.json` digest is the pin's; the run stops here otherwise, and records the sminos and `task` versions it ran. As `S`, the released command refuses three assigns, each exit 2: one attaching a text file, one a PNG a byte past 16 MiB, and one attaching two files of one name from two directories. `sminos task list --all --json` then holds no task, and `tasks/files/` names nothing a task holds.
2. As `S`, one command assigns a needed task with the PNG and the WebM fixtures attached; its body is a list of two steps with `![the console](console.png)` between them, one block of HTML that holds a link and a script, the script fetching the rig's address and writing what it could reach, and a sentence with a colored `<span>`. A second needed task is assigned with the same PNG and no body; it stays open to the run's end.
3. The paired page's card of the first task draws the picture between the two steps and the video under "Attached". The picture pressed opens at full size. The video pressed plays: its time moves.
4. The frame is drawn under the list in the board's colors, as tall as its content. Read from the frame: the fetch over `https` of the name the rig maps to its server answered `ok`, and the same over plain `http` was refused; `parent.document` and `localStorage` gave nothing; a fetch of the page's `/api/tasks` failed. The page's own document holds no script and no element of the block's. The link in the block, to the rig's mapped `https` name, is pressed: a new tab opens at that address with no opener (in Safari, K42's Open is pressed where M3 found it needed), and the page's address and the frame's are what they were. The span's word is colored.
5. As `S`, `sminos task comment <id> "after step 2" --attach console.png`: within two seconds the comment and its picture are on the card.
6. On the page, a screenshot is pasted into the note and Comment pressed with no words: the verdict is `applied`, and `sminos task show <id> --json` holds the outcome with one file and `form` 3. From the rig's shell, `sminos task show <id>` prints the file's path, and the file there is byte for byte the screenshot.
7. On the same card, still open, a text file is picked: its tile shows its sentence, nothing was staged, and `tasks/files/` holds what it held.
8. The MP4 fixture is picked and Done pressed with no note: `applied`; the done's outcome holds the video and `form` 3; the file at its path is the bytes picked.
9. From the rig's shell, `sminos task stage` copies a second PNG that no task names. The rig sets the modification time of that copy, and of the copy the tasks name, back by two days, and runs the tasks' hourly duty once, as the daemon runs it, from the installed plugin. The first copy is gone and the second is there. (That a task removed after its 30 days takes its files is M1's tests': the installed command has no clock a rig can move.)
10. **An older sminos over this store.** The rig restarts its `mawsd` with the command it is to run (`MAWS_SMINOS_CLI`) set to the last sminos release before M1's, taken from its commit by `git archive`, over the same scratch home, which the version 7 command wrote. That command's `sminos task list --json` carries `"set":6`. The page lists both tasks; the second task's open card draws no file and offers no Attach, and a paste into its note attaches nothing; the first task's body draws its image as before this child, and its frame as in step 4. The rig then restores the released command.
11. The pictures of M8's Decisions, of the page.

The app, on the same head: steps 2 to 8 and 10 on the Tasks page, with the MP4 fixture in the body's place of the WebM; the block's script fetches a name the rig maps to its loopback server (`--host-resolver-rules`) rather than the loopback address, which the app refuses from a frame (J6's first condition), and its report shows the address itself refused; the frame's report also shows no preload global of the app's; the link pressed makes no window of the app's, and the e2e's seam log holds one opening of its address in the default browser, through the board's own opening; and the app's pictures where `e2e:lane-a`'s do not already hold them.

## Outcomes & Retrospective

Pending — written when the child closes.

## For the composite's writer

Each entry is a sentence of the composite this child's work makes false or incomplete, with the replacement proposed. The composite was written with this document, so what stands here is what a milestone has yet to produce.

1. **X1, "its digest is recorded here when it is published"** (version 7). Proposed, when M1 merges: the pull request, the sminos and `task` versions and the digest, in X1 and in the Tracking Map.
2. **B7's Status and the Tracking Map's row**, at each landing: M1's pull request; MAWS's two.
3. **B7's Edges, "the consent of the holders"**: each of J1 to J8 as answered, and any that came back in another form, with what it changed in D8 or D9 (a no to J6 changes R24's "and the network" in the app, and is the owner's).
4. **For B2's document's writer, in MAWS**: its P15 ("The board has no body route") ends with J1; its ESLint block gains the two neutral directories.
5. **D9, "the app reaches only the public network"**: proposed, add the one exception the owner accepted on 2026-12-04 ("Accept as known limit"): a sealed frame's WebTransport is not judged by main's request filter and can reach a local address; every other path is held to the public internet (J6's WebTransport bullet holds the runs).
6. **For the question sheet's holder**: the neutral parts' interfaces as built (§33 to §37), once B7b lands, as what the sheet's own child imports.

**Decisions a reviewer is likely to raise, each with its reason here so it is not raised twice.**

- *Why no range-serving address for video* (Y18): on the page it is an address no credential guards; in the app, a second source in main for a file of at most 64 MiB on the same machine.
- *Why a frame's link opens with no host shown and no confirmation* (Y27): the owner ruled that it opens in the browser (the composite's R25). It opens only on a live press, checked by the parent, so a script cannot open one unasked.
- *Why the page's frame can reach an `https` local service and the app's cannot* (J6's first condition; the owner's https-only ruling): main's filter can judge an address; a content policy cannot express a range, and the browser lets a loopback-served frame reach loopback. The page refuses plain `http` and `ws`; what remains is the composite's D9's.
- *Why the app also routes a link through the parent, where the writer ruled it for the page* (Y27): one policy for both surfaces cannot carry `allow-popups` on one and not the other, and the parent's press check is stronger than main's handler, which cannot tell a press from a script.
- *Why the words are not measured* (Y17): they add definitions of an interface and no rule; the repository's rule asks a run for weakening a rule with evidence behind it.
- *Why comments are not Markdown* (Y10): every comment already written would draw differently, and no failure asks for it.
