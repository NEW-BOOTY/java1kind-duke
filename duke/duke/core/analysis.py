# Copyright © 2026 Devin B. Royal. All Rights Reserved.
"""Software analysis engine (Part XIV) — authorized inspection only.

Static analysis only: archive inspection (zip/tar listings without
extraction to disk), binary metadata (magic bytes, size, hashes),
file-format recognition, dependency identification. Unknown binaries
are NEVER executed. Dynamic execution is not implemented.
"""
from __future__ import annotations

import hashlib
import os
import tarfile
import zipfile

MAGIC = [
    (b"\x7fELF", "ELF executable/shared object"),
    (b"MZ", "PE/Windows executable"),
    (b"\xca\xfe\xba\xbe", "Java class / Mach-O fat"),
    (b"PK\x03\x04", "ZIP archive (incl. JAR/WAR)"),
    (b"\x1f\x8b", "gzip data"),
    (b"%PDF", "PDF document"),
    (b"\x89PNG", "PNG image"),
    (b"#!", "script with shebang"),
]


def identify_format(path: str) -> dict:
    with open(path, "rb") as f:
        head = f.read(16)
    fmt = "unknown"
    for magic, name in MAGIC:
        if head.startswith(magic):
            fmt = name
            break
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(65536)
            if not b:
                break
            h.update(b)
    return {"path": path, "size": os.path.getsize(path), "format": fmt,
            "sha256": h.hexdigest(), "executed": False}


def inspect_archive(path: str) -> dict:
    fmt = identify_format(path)
    entries: list[str] = []
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            entries = z.namelist()[:5000]
    elif tarfile.is_tarfile(path):
        with tarfile.open(path) as t:
            entries = [m.name for m in t.getmembers()[:5000]]
    else:
        return {**fmt, "archive": False, "entries": []}
    return {**fmt, "archive": True, "entry_count": len(entries),
            "entries": entries[:500]}
# Copyright © 2026 Devin B. Royal. All Rights Reserved.
