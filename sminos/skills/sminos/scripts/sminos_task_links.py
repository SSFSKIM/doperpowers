"""The Task Board's writer's reading: the files a body or an agent's comment links by a path, and the places the board
never copies from (child B9 of docs/doperpowers/specs/2026-11-27-task-board-design.md, D2 and D9; its execution
document docs/doperpowers/plans/2026-12-06-task-board-b9-linked-files.md, §48, N1 to N5 and N12). It reads no store;
the reading is pure, and a Guard looks only at the places it holds and the path it is asked to open. The tasks'
module (sminos_tasks) calls both.

    links_in(text) -> [{"path", "written", "image"}]   # every link the writer reads, in the order they stand
    resolve(path, withheld) -> real                    # links expanded a part at a time, the privacy test first
    Guard(homes, sminos_home, withheld).named(path, real) -> bool  # a never place by name (case, firmlinks folded)
    Guard(...).open(real) -> fd                          # the file reached with no link followed; Never by identity

The reading reads fewer links than the card and never more (D2): where it names a path for a destination, MAWS's
drawing of the same words draws a link that opens that path. So wherever it cannot tell how a Markdown parser reads a
span, it reads no link there. §48's six sentences are its rule; beyond them, each place the parser could take a
bracket for something else holds none: a paragraph that runs on after a backtick, a dollar or an HTML tag that
nothing closes, to the next blank line; a link inside a raw HTML tag; a link whose source holds a `|` (a table's
cell would split it); one whose `[` follows a `]`, or whose text begins `^` (a reference's or a footnote's form);
where the text holds `]:` (a definition, so a bracket could be a reference), one whose text holds a bracket; one
directly after a word holding `://`, `www.` or `@` (a literal URL could run into it); a line indented as code after
anything but a paragraph's line (its columns counted with tab stops of 4), or by four columns after a list marker;
a paragraph that begins `[` and holds `]:`, to the next blank line (a reference definition, whose title the card
draws as text and which may run on); a table's row with more cells than its header (the card draws no cell past the
header's count). A fence closes only at a line whose leading run is the opening line's, `>` for `>`, with list
markers spaces. The published table
(sminos/types/tasks/examples/links.json) holds both readings to it, and the MAWS check of its execution document,
N6, holds MAWS's to the same table.
"""

import errno
import os
import re
import stat
import unicodedata

SCHEME = re.compile(r"[a-zA-Z][a-zA-Z0-9+.-]*:", re.ASCII)            # matched at the destination's start
LINE = re.compile(r"(?:#L(\d+)(?:C\d+)?(?:-L?\d+(?:C\d+)?)?|:(\d+)(?::\d+)?(?:-\d+(?::\d+)?)?)$", re.ASCII)
FILE = re.compile(r"file://(?:localhost)?(?=/)", re.ASCII | re.IGNORECASE)  # matched at the start: the path follows
PATH_MAX = 1024
PLAIN = frozenset("/._-~+@,=:")

LONE_CR = re.compile("\r(?!\n)")
ATX = re.compile(r"#{1,6}(?:[ \t]|$)")
SPAN_MARKS = "`$"                 # a code span's and inline math's: a run of n opens what the next run of n closes
RAW_END = {"script": "</script>", "pre": "</pre>", "style": "</style>", "textarea": "</textarea>"}
RAW_OPEN = re.compile(r"<(script|pre|style|textarea)", re.IGNORECASE)


# ------------------------------------------------------------ lines and blocks (§48, sentence 2)


def _lead(line):
    """(lead, content, quotes, marker, gap): the leading run of spaces, tabs, `>` and list markers (`-`, `*`, `+`, or
    digits and then `.` or `)`), what follows it, how many `>` it holds, whether it holds a list marker, and the
    whitespace directly before the content."""
    i, n, quotes, marker, gap_from = 0, len(line), 0, False, 0
    while i < n:
        c = line[i]
        if c in " \t":
            i += 1
            continue
        if c == ">":
            quotes += 1
        elif c in "-*+":
            marker = True
        elif c.isdigit() and c.isascii():
            j = i
            while j < n and line[j].isascii() and line[j].isdigit():
                j += 1
            if j < n and line[j] in ".)":
                marker = True
                i = j
            else:
                break
        else:
            break
        i += 1
        gap_from = i
    return line[:i], line[i:], quotes, marker, line[gap_from:i]


def _wide(ws):
    return "\t" in ws or len(ws) >= 4


def _column(ws):
    """The column a run of spaces and tabs reaches, a tab moving to the next stop of 4 (CommonMark's)."""
    c = 0
    for ch in ws:
        c = c + 4 - c % 4 if ch == "\t" else c + 1
    return c


DELIMITER = re.compile(r"\|?[ \t]*:?-+:?[ \t]*(?:\|[ \t]*:?-+:?[ \t]*)*\|?[ \t]*")


def _cells(content):
    """How many cells a table's row holds, a `|` at either end taken off: the `|` between them counted."""
    c = content.strip(" \t")
    c = c[1:] if c.startswith("|") else c
    c = c[:-1] if c.endswith("|") else c
    return c.count("|") + 1


def _fence_open(content):
    """(char, length) of a fence that opens at this content, or None."""
    for ch, least in (("`", 3), ("~", 3), ("$", 2)):
        k = len(content) - len(content.lstrip(ch))
        if k >= least:
            return ch, k
    return None


def _fence_closes(line, fence):
    ch, length, quotes, column = fence
    if column is None:
        return False
    i = 0
    while i < len(line) and line[i] in " \t>":
        i += 1
    lead = line[:i]
    if "\t" in lead or lead.count(">") != quotes or len(lead) != column:
        return False
    rest = line[i:]
    k = len(rest) - len(rest.lstrip(ch))
    return k >= length and rest[k:].strip(" \t") == ""


def _html_open(content):
    """The end of an HTML block that opens at this content: a string a line holds that closes it, "" for the next
    blank line, or None where no block opens."""
    if len(content) < 2 or content[0] != "<" or not (content[1].isascii() and content[1].isalpha()
                                                      or content[1] in "/!?"):
        return None
    m = RAW_OPEN.match(content)
    if m:
        return RAW_END[m.group(1).lower()]
    if content.startswith("<!--"):
        return "-->"
    if content.startswith("<?"):
        return "?>"
    if content.startswith("<![CDATA["):
        return "]]>"
    if content.startswith("<!"):
        return ">"
    return ""


def _holds(line, mark, after=0):
    return (line.lower() if mark.startswith("</") else line).find(mark, after) >= 0


def _blocks(lines):
    """Each line's class, and its content where it is read: ("blank"), ("out") for a line no link is read from (a
    fence, an HTML block, an indented line read as code), ("empty") for a line whose content is nothing, ("own",
    content) for a line that is its own paragraph (a heading, a table's row, a setext underline), or ("text",
    content, quotes, marker) for a line of a paragraph. A table's row with more cells than its header is "out": the
    card draws no cell past the header's count."""
    out, fence, html, prev = [], None, None, None
    row, table = None, None      # the counts the line before may hold, where it was a row; a table's header count
    for raw in lines:
        if fence is not None:
            if _fence_closes(raw, fence):
                fence = None
            out.append(("out",))
            prev = "out"
            continue
        if html is not None:
            if html == "":
                if raw.strip(" \t") == "":
                    html = None
                    out.append(("blank",))
                    prev = "blank"
                    continue
            elif _holds(raw, html):
                html = None
            out.append(("out",))
            prev = "out"
            continue
        if raw.strip(" \t") == "":
            out.append(("blank",))
            prev, row, table = "blank", None, None
            continue
        lead, content, quotes, marker, gap = _lead(raw)
        opens = _fence_open(content)
        if opens is not None:
            fence = (opens[0], opens[1], quotes, None if "\t" in lead else len(lead))
            out.append(("out",))
            prev, row, table = "out", None, None
            continue
        end = _html_open(content)
        if end is not None:
            if end and _holds(content, end, {"-->": 4, "?>": 2, "]]>": 9}.get(end, 1)):
                end = None
            html = end
            out.append(("out",))
            prev, row, table = "out", None, None
            continue
        if raw.strip(" \t>") == "":
            row = table = None          # a quoted blank line ends a table as a blank one does; a row of a list
                                        # marker alone (`--`) is a row, not a blank
        bare = raw.lstrip(" \t>")
        if "|" in bare:
            # A row's cells, counted on the line as it stands and past what _lead took for a list marker (a
            # delimiter `--- | ---` is no list). The width is the header's count that the delimiter's own matches;
            # where none does, the fewest; a row's is its most.
            counts = {_cells(bare), _cells(content)}
            if row is not None and table is None and (DELIMITER.fullmatch(bare) or DELIMITER.fullmatch(content)):
                own = _cells(bare) if DELIMITER.fullmatch(bare) else _cells(content)
                table = own if own in row else min(row | counts)
                out.append(("out",))
                prev, row = "out", None
                continue
            if table is not None and max(counts) > table:
                out.append(("out",))
                prev, row = "out", None
                continue
            row = counts
        else:
            row = None
        indented = _column(raw[:len(raw) - len(raw.lstrip(" \t"))]) >= 4
        if indented and prev != "text" or _wide(gap) and (quotes or marker) and (marker or prev != "text"):
            out.append(("out",))
            prev = "out"
            continue
        if content.strip(" \t") == "":
            out.append(("empty",))
            prev = "empty"
            continue
        if ATX.match(content) or "|" in content or content.rstrip(" \t").strip("=") == "" \
                or content.rstrip(" \t").strip("_") == "":
            out.append(("own", content))
            prev = "own"
            continue
        out.append(("text", content, quotes, marker))
        prev = "text"
    return out


def _paragraphs(lines):
    """The paragraphs links are read in, each a list of contents, and whether a span left open before it in the same
    run of lines (to the next blank line) holds it whole: [(text, run)], run counted from 0 at each blank line."""
    paras, cur, run, quotes = [], None, 0, None
    for b in _blocks(lines):
        kind = b[0]
        if kind == "text" and cur is not None and not b[3] and b[2] == quotes:
            cur.append(b[1])
            continue
        if cur is not None:
            paras.append(("\n".join(cur), run))
            cur = None
        if kind == "blank":
            run += 1
        elif kind == "own":
            paras.append((b[1], run))
        elif kind == "text":
            cur, quotes = [b[1]], b[2]
    if cur is not None:
        paras.append(("\n".join(cur), run))
    return paras


# ------------------------------------------------------------ inline: spans, tags, links (§48, sentences 3 and 4)


def _run_end(s, i, ch):
    j = i
    while j < len(s) and s[j] == ch:
        j += 1
    return j


def _span_close(s, i, ch, length):
    """The index after the run of exactly `length` `ch` that closes the run at `i`, or -1."""
    j = _run_end(s, i, ch)
    while True:
        k = s.find(ch, j)
        if k < 0:
            return -1
        e = _run_end(s, k, ch)
        if e - k == length:
            return e
        j = e


def _tag_end(s, i):
    """The index after the HTML tag, comment, declaration or autolink that may start at the `<` at `i`; i + 1 where
    none can start there, -1 where one starts and nothing in the paragraph ends it."""
    nxt = s[i + 1:i + 2]
    if not (nxt.isascii() and nxt.isalpha() or nxt in ("/", "!", "?")) or nxt == "":
        return i + 1
    for start, end in (("<!--", "-->"), ("<?", "?>"), ("<![CDATA[", "]]>")):
        if s.startswith(start, i):
            k = s.find(end, i + len(start))
            return -1 if k < 0 else k + len(end)
    quote = None
    for k in range(i + 1, len(s)):
        c = s[k]
        if quote:
            if c == quote:
                quote = None
        elif c in "\"'":
            quote = c
        elif c == ">":
            return k + 1
    return -1


def _space(s, i, lines=1):
    """After spaces, tabs and at most `lines` line endings: (index, whether only spaces were passed)."""
    only = True
    while i < len(s) and s[i] in " \t\n":
        if s[i] != " ":
            only = False
            if s[i] == "\n":
                lines -= 1
                if lines < 0:
                    return -1, False
        i += 1
    return i, only


def _resource(s, i):
    """An inline resource at the `(` at `i`, as Markdown takes one (no escape stands in a paragraph read here): its
    `)`'s index, its destination, whether it was in angle brackets, and whether its whitespace was spaces alone and
    its title held no line ending (the reading's form, §48's sentence 4). None where no resource stands there."""
    j, plain = _space(s, i + 1)
    if j < 0 or j >= len(s):
        return None
    dest, angle = "", False
    if s[j] == "<":
        k = j + 1
        while k < len(s) and s[k] not in "<>\n":
            k += 1
        if k >= len(s) or s[k] != ">":
            return None
        dest, angle, j = s[j + 1:k], True, k + 1
        if j < len(s) and s[j] not in " \t\n)":
            return None
    elif s[j] != ")":
        k, depth = j, 0
        while k < len(s):
            c = s[k]
            if c == "(":
                depth += 1
                if depth > 32:
                    return None
            elif c == ")":
                if depth == 0:
                    break
                depth -= 1
            elif c == " " or ord(c) < 32 or ord(c) == 127:
                break
            k += 1
        if depth:
            return None
        dest, j = s[j:k], k
    before = j
    j, only = _space(s, j)
    if j < 0 or j >= len(s):
        return None
    plain = plain and only
    if j > before and s[j] in "\"'(":
        close = ")" if s[j] == "(" else s[j]
        k = j + 1
        while k < len(s) and s[k] != close:
            if s[j] == "(" and s[k] == "(":
                return None
            k += 1
        if k >= len(s):
            return None
        title = s[j + 1:k]
        if "\n\n" in title:
            return None
        plain = plain and "\n" not in title
        j, only = _space(s, k + 1)
        if j < 0 or j >= len(s):
            return None
        plain = plain and only
    if s[j] != ")":
        return None
    return j, dest, angle, plain


def _forms(s):
    """The links and images Markdown makes of a paragraph, left to right as CommonMark pairs brackets, and every
    bracket pair followed by `(`, a link or not: (links, pairs, cut). `cut`: a span, or a tag, that nothing in the
    paragraph closes stood there, and nothing after it was read. A link is (open, close, end, dest, angle, plain,
    image): its `[` (or `!`), its `]`, its `)`."""
    links, pairs, openers = [], [], []    # an opener: [index, image, active]
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c in SPAN_MARKS:
            e = _run_end(s, i, c)
            k = _span_close(s, i, c, e - i)
            if k < 0:
                return links, pairs, True
            i = k
        elif c == "<":
            k = _tag_end(s, i)
            if k < 0:
                return links, pairs, True
            i = k
        elif c == "[" or c == "!" and s[i + 1:i + 2] == "[":
            openers.append([i, c == "!", True])
            i += 2 if c == "!" else 1
        elif c == "]" and openers:
            o = openers.pop()
            follows = s[i + 1:i + 2] == "("
            if follows:
                pairs.append((o[0], i))
            got = _resource(s, i + 1) if o[2] and follows else None
            if got is None:
                i += 1
                continue
            end, dest, angle, plain = got
            links.append((o[0], i, end, dest, angle, plain, o[1]))
            if not o[1]:
                for x in openers:
                    if not x[1]:
                        x[2] = False
            i = end + 1
        else:
            i += 1
    return links, pairs, False


def _nested(links, pairs):
    """The opens of the links that stand inside the text of another bracket pair followed by `(`, or hold one."""
    spans = sorted(set(pairs) | {(o, c) for o, c, *_ in links})
    out, stack = set(), []
    for o, c in spans:
        while stack and stack[-1][1] < o:
            stack.pop()
        if stack:
            out.add(o)
            out.update(x[0] for x in stack)
        stack.append((o, c))
    return out


def _word_starts(s):
    """For each index of `s`, where the run of characters other than spaces, tabs and line feeds that ends there
    begins: one pass, so each link's word is found at once."""
    out, start = [0] * (len(s) + 1), 0
    for k, c in enumerate(s):
        out[k] = start
        if c in " \t\n":
            start = k + 1
    out[len(s)] = start
    return out


# ------------------------------------------------------------ the destination (§48, sentences 5 and 6)


def _plain_char(c):
    return c in PLAIN or unicodedata.category(c)[0] in "LMN"


def read_destination(dest, angle):
    """(path, written) of a plain destination, or None (N2, N3, N5)."""
    if not dest or len(dest) > PATH_MAX:
        return None
    m = FILE.match(dest)
    if m:
        rest = dest[m.end():]
    elif SCHEME.match(dest):
        return None
    else:
        rest = dest
    if rest.startswith("//"):
        return None
    line = LINE.search(rest)
    hashes = [k for k, c in enumerate(dest) if c == "#"]
    if len(hashes) > 1 or hashes and not (line and rest[line.start()] == "#"):
        return None
    for k, c in enumerate(dest):
        if c == "#" or _plain_char(c):
            continue
        if c == " " and angle and 0 < k < len(dest) - 1:
            continue
        return None
    path = rest[:line.start()] if line else rest
    if not path:
        return None
    if rest.startswith("/") and any(p in (".", "..") for p in path.split("/") + rest.split("#")[0].split("/")):
        return None
    return path, rest


def links_in(text):
    """Every link the writer reads in `text`, in the order they stand, a path as often as it is written: {"path",
    "written", "image"}. Never fails: anything it cannot tell holds no link."""
    if not isinstance(text, str):
        return []
    if text.startswith("﻿"):
        text = text[1:]
    if LONE_CR.search(text):
        return []
    defines = "]:" in text
    lines = [x[:-1] if x.endswith("\r") else x for x in text.split("\n")]
    out, dead = [], None
    for s, run in _paragraphs(lines):
        if run == dead:
            continue
        if "\\" in s or s.startswith("[") and "]:" in s:
            dead = run      # a backslash, or a reference definition: its title is text, and may run on
            continue
        links, pairs, cut = _forms(s)
        if cut:
            dead = run
        inner = _nested(links, pairs)
        starts = _word_starts(s) if links else None
        for o, c, end, dest, angle, plain, image in links:
            label = s[o + (2 if image else 1):c]
            if (o in inner or not plain or "|" in s[o:end + 1] or label.startswith("^")
                    or o > 0 and s[o - 1] == "]" or defines and ("[" in label or "]" in label)):
                continue
            w = s[starts[o]:o]
            if "://" in w or "www." in w.lower() or "@" in w:
                continue
            read = read_destination(dest, angle)
            if read is not None:
                out.append({"path": read[0], "written": read[1], "image": image})
    return out


# ------------------------------------------------------------ the places the board never copies from (N12)

HOME_PLACES = (".ssh", ".gnupg", ".aws", ".azure", ".kube", ".config/claude-secrets", ".config/gcloud", ".config/gh",
               ".config/hcloud", ".config/op", ".config/devcloud", "Library/Keychains",
               # devcloud's Google provider activates the seed in a gcloud configuration of its own here
               # (devcloud/driver/providers/gce, Gcloud: CLOUDSDK_CONFIG)
               ".local/state/devcloud")
HOME_FILES = (".docker/config.json", ".codex/auth.json", ".claude/.credentials.json")
# A devcloud host's own state, which its boot writes (devcloud/boot/devcloudlib): /etc/devcloud/env, readable by the
# session's user, holds the profile's secret values; /var/lib/devcloud holds the credential ledger and the secret
# manager's gcloud configuration. None of it is a task's content.
SYSTEM_PLACES = ("/etc/devcloud", "/var/lib/devcloud", "/var/lib/devcloud-adopt", "/run/devcloud")
NAMES = (".env", ".netrc", ".pgpass", ".git-credentials", ".npmrc", ".credentials.json")
NAME_ENDS = (".pem", ".key", ".p12", ".pfx", ".keychain-db")
KEY_NAMES = ("id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")
DATA_VOLUME = "/system/volumes/data/"     # macOS's firmlinks: /System/Volumes/Data/Users/x is /Users/x
SYMLINKS_MAX = 40                         # links followed in one path, as the system bounds them
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_PATH", 0)


class Never(Exception):
    """The file a link names stands in a place the board never copies from."""


class Withheld(Exception):
    """A path the privacy check withholds: nothing at or beneath it is looked at."""


def _never_withheld(p):
    return False


def resolve(path, withheld=_never_withheld):
    """`path` (absolute) with every link in it expanded, one part at a time as the system resolves it, for a path
    that names a file: each part lstat'ed, a link's destination put in its place (at most SYMLINKS_MAX), every part
    before the last a directory that exists (so `absent/../x` fails), a trailing slash only on a directory.
    `withheld(p)` is asked of each path before it is looked up, a link's destination's parts among them, so nothing
    beneath a folder it refuses is looked at: Withheld where it answers true. An OSError as the system's own
    (ENOENT, ENOTDIR, ELOOP). The result holds no link and no `.` or `..` part."""
    if withheld(path):      # the path as written, before its first part: a firmlink's name may not resolve here
        raise Withheld(path)
    parts = [x for x in path.split("/") if x]
    if path.endswith("/") and parts:
        parts.append(".")
    parts.reverse()
    done, followed = "/", 0
    while parts:
        part = parts.pop()
        if part == ".":
            continue
        if part == "..":
            done = os.path.dirname(done)
            continue
        nxt = os.path.join(done, part)
        if withheld(nxt):
            raise Withheld(nxt)
        st = os.lstat(nxt)
        if stat.S_ISLNK(st.st_mode):
            followed += 1
            if followed > SYMLINKS_MAX:
                raise OSError(errno.ELOOP, os.strerror(errno.ELOOP), nxt)
            target = os.readlink(nxt)
            more = [x for x in target.split("/") if x]
            if target.endswith("/") and more:
                more.append(".")
            parts.extend(reversed(more))
            if target.startswith("/"):
                done = "/"
            continue
        if parts and not stat.S_ISDIR(st.st_mode):
            raise OSError(errno.ENOTDIR, os.strerror(errno.ENOTDIR), nxt)
        done = nxt
    return done


def unaliased(p):
    """`p` as macOS names it outside its data volume's firmlinks, for a test by name: the path is never opened so."""
    return p[len(DATA_VOLUME) - 1:] if p.casefold().startswith(DATA_VOLUME) else p


def _fold(p):
    return unaliased(p).casefold()


def _beneath(x, place):
    return x == place or x.startswith(place.rstrip("/") + "/")


def _named_never(name):
    n = name.casefold()
    if n in NAMES or n.startswith(".env.") or n.endswith(NAME_ENDS):
        return True
    return n.startswith(KEY_NAMES) and not n.endswith(".pub")


class Guard:
    """The places a command's links are held to (N12), read once: each as named and as its own real path,
    case-folded and firmlinks folded, and by its identity (st_dev, st_ino) where it stands, which names no alias can
    hide. `homes`: the home links are resolved under and the account's own, each screened. A place is resolved as a
    link's path is (resolve, under `withheld`): one the privacy check withholds is held by its name alone, never
    looked at; one not there is held by its name."""

    def __init__(self, homes, sminos_home, withheld=_never_withheld, cwd=None):
        self.withheld = withheld
        self.dirs, self.files, self.dir_ids, self.file_ids = set(), set(), set(), set()
        for home in homes:
            for p in HOME_PLACES:
                self._place(os.path.join(home, p), self.dirs, self.dir_ids)
            for p in HOME_FILES:
                self._place(os.path.join(home, p), self.files, self.file_ids)
        for p in SYSTEM_PLACES:
            self._place(p, self.dirs, self.dir_ids)
        for named in (os.environ.get("DEVCLOUD_SEED_FILE"),
                      # the engine's credentials where CLAUDE_CONFIG_DIR puts its configuration elsewhere
                      os.environ.get("CLAUDE_CONFIG_DIR") and os.path.join(os.environ["CLAUDE_CONFIG_DIR"],
                                                                         ".credentials.json")):
            if named:
                # anchored as its reader anchors it (devcloud's driver, a Path): to the working directory, its parts
                # as written, so a `..` after a link is resolved by the walk, not collapsed by name
                named = os.path.expanduser(named)
                if not named.startswith("/"):
                    if cwd is None:
                        continue
                    named = os.path.join(cwd, named)
                self._place(named, self.files, self.file_ids)
        self.store, self.store_ids = set(), set()
        self.kept, self.kept_ids = set(), set()
        self._place(sminos_home, self.store, self.store_ids)
        self._place(os.path.join(sminos_home, "tasks", "files"), self.kept, self.kept_ids)

    def _place(self, p, names, ids):
        names.add(_fold(p.rstrip("/") or "/"))
        try:
            real = resolve(p, self.withheld)
            st = os.stat(real)
        except (Withheld, OSError, ValueError):
            return
        names.add(_fold(real.rstrip("/") or "/"))
        ids.add((st.st_dev, st.st_ino))

    def named(self, path, real):
        """Whether a file at `path` (as resolved) whose real path is `real` stands, by name, in a place the board never
        copies from: beneath a credential place, the file DEVCLOUD_SEED_FILE names, beneath the sminos home but its
        tasks/files/, or named as a key's, an environment's or a credentials file is."""
        paths = {_fold(path), _fold(real)}
        if any(_beneath(x, d) for x in paths for d in self.dirs) or paths & self.files:
            return True
        for x in paths:
            if any(_beneath(x, s) for s in self.store) and not any(_beneath(x, k) and x != k for k in self.kept):
                return True
        return any(_named_never(os.path.basename(q.rstrip("/"))) for q in (path, real))

    def open(self, real):
        """A descriptor of the file at `real`, an absolute path holding no link, reached one part at a time beneath
        directory descriptors with no link followed (O_NOFOLLOW at each part, the last opened without blocking), so
        the file read is the file checked. Raises Never where a directory it passes, or the file, is a never place by
        identity; an OSError where a part is a link (a swap since the path was resolved) or cannot be opened."""
        parts = [x for x in real.split("/") if x]
        fd = os.open("/", DIR_FLAGS)
        store = kept = False
        try:
            for i, part in enumerate(parts):
                st = os.fstat(fd)
                ident = (st.st_dev, st.st_ino)
                if ident in self.dir_ids:
                    raise Never()
                store, kept = store or ident in self.store_ids, kept or ident in self.kept_ids
                last = i == len(parts) - 1
                nfd = os.open(part, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK if last else DIR_FLAGS, dir_fd=fd)
                os.close(fd)
                fd = nfd
            st = os.fstat(fd)
            ident = (st.st_dev, st.st_ino)
            if ident in self.file_ids or ident in self.dir_ids or store and not kept:
                raise Never()
            return fd
        except BaseException:
            os.close(fd)
            raise
