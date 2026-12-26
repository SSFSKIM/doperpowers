"""git's index file, read here: asking git for the same costs another program's start on every submission, and the marks
that keep git from looking at a file are cleared in a copy without one. The format is git's gitformat-index, versions 2
to 4."""

import hashlib

ATTRIBUTES = b".gitattributes"
_VALID, _EXTENDED = 0x80, 0x40      # assume-unchanged, and that a second pair of flag bytes follows: the first one's bits
_SKIP = 0x40                        # skip-worktree, in the second
_DIRECTORY = b"\0\0\x40\0"          # an entry of a sparse index for all that lies below it


def _header(data):
    version = int.from_bytes(data[4:8], "big")
    if data[:4] != b"DIRC" or version not in (2, 3, 4):
        raise ValueError("not an index git writes")
    return version, int.from_bytes(data[8:12], "big")


def marked(data, hashed):
    """(where the flags of the entries are that git is told not to look at, whether parts of the index lie elsewhere: in
    another file, or in trees). `hashed` is the length of an object's name."""
    version, count = _header(data)
    at, flags, found, apart = 12, 40 + hashed, [], False
    for _ in range(count):
        high = data[at + flags]
        if high & 0xC0 and (high & _VALID or data[at + flags + 2] & _SKIP):
            found.append(at + flags)
            apart = apart or data[at + 24:at + 28] == _DIRECTORY
        if version == 4:
            at += flags + (4 if high & _EXTENDED else 2)
            while data[at] & 0x80:
                at += 1
            at = data.index(0, at + 1) + 1
            continue
        size = (high & 15) << 8 | data[at + flags + 1]
        if size == 0xFFF:       # that long or longer
            name = at + flags + (4 if high & _EXTENDED else 2)
            size = data.index(0, name) - name
        # The name ends in one to eight zeros, up to a multiple of eight; the second flags count to it.
        at += (flags + (4 if high & _EXTENDED else 2) + size + 8) & ~7
    while at < len(data) - hashed:
        apart = apart or data[at:at + 4] == b"link"
        at += 8 + int.from_bytes(data[at + 4:at + 8], "big")
    return found, apart


def unmarked(data, found, hashed):
    """The index with the marks at `found` cleared, and the sizes of their files, so that git reads them: while a mark
    stood it kept no watch on whether the time beside it still tells (an edit in the second of the last look)."""
    data = bytearray(data[:-hashed])
    for at in found:
        if data[at] & _EXTENDED:
            data[at + 2] &= ~_SKIP & 0xFF
        data[at] &= ~_VALID & 0xFF
        data[at - hashed - 4:at - hashed] = bytes(4)
    return bytes(data) + (hashlib.sha1 if hashed == 20 else hashlib.sha256)(data).digest()


def files(data, hashed):
    """[(path, mode, size on the disk, object's name, the entry's own bytes)] of the regular files, as bytes and numbers."""
    version, count = _header(data)
    at, flags, found, path = 12, 40 + hashed, [], b""
    for _ in range(count):
        begin, high = at, data[at + flags]
        at += flags + (4 if high & _EXTENDED else 2)
        if version == 4:
            byte = data[at]
            cut = byte & 0x7F
            while byte & 0x80:
                at += 1
                byte = data[at]
                cut = (cut + 1) << 7 | byte & 0x7F
            end = data.index(0, at + 1)
            path = path[:len(path) - cut] + data[at + 1:end]
            at = end + 1
        else:
            end = data.index(0, at)
            path = data[at:end]
            at = begin + ((end - begin + 8) & ~7)
        if data[begin + 26] >> 4 == 8:      # 100644 and 100755; a link's text and a nested repository are not converted
            found.append((path, int.from_bytes(data[begin + 24:begin + 28], "big"),
                          int.from_bytes(data[begin + 36:begin + 40], "big"), data[begin + 40:begin + flags].hex(),
                          data[begin:end]))
    return found
