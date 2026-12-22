"""MAWS RW0's X1 export, pinned for offline use. See README for provenance."""
import functools
import gzip
import hashlib
import json
from pathlib import Path
import re
import string

VERSION = "rw-x2.2"
SHA256 = "fbe72b48e8a75ba22b82b9f0d7244609be6de28c6e06f7b97edbb03fda09e09f"


def validate(export):
    raw = json.dumps(export, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError("catalog-mismatch")


@functools.lru_cache(maxsize=1)
def catalog():
    with gzip.open(Path(__file__).with_name("catalog.json.gz")) as f:
        export = json.load(f)
    validate(export)
    return export


def trial(barrier):
    m = re.fullmatch(r"[a-f0-9]{32}:([^#]+)#(0|[1-9][0-9]?)", barrier)
    if m:
        for row in catalog()["roster"]:
            if row["key"] == m[1] and int(m[2]) < row["count"]:
                return row, int(m[2])
    raise ValueError("invalid-barrier")


def record(ordinal, j):
    return f"{ordinal:08d}{j:08d}" + (string.ascii_uppercase * 10)[:239] + "\n"
