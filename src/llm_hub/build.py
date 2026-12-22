"""Which LLM Hub build a process is running, and whether the installed one has changed since it started.

An app starts `llm-hub serve` once and keeps it running, so after an update it can go on serving the old code until
the app is restarted. The installed build is identified by its wheel RECORD (the hash of every installed file, rewritten
by every `uv tool install --reinstall`, even between builds with the same version number). A server records it at start
and, on each tool call, compares the RECORD file's stat (one system call), re-hashing it only when the stat changed.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

import llm_hub

DIST = "llm-hub"


def record_path() -> Path | None:
    """The RECORD of the installed distribution this process imported LLM Hub from, or None when it wasn't
    installed from a wheel (running from a source checkout, an editable install, tests)."""
    try:
        dist = metadata.distribution(DIST)
    except metadata.PackageNotFoundError:
        return None
    files = dist.files or []
    record = next((f for f in files if f.name == "RECORD" and f.parent.name.endswith(".dist-info")), None)
    if record is None:
        return None
    path = Path(dist.locate_file(record))
    package = Path(llm_hub.__file__).resolve().parent
    # Only when the package this process loaded sits beside that RECORD and the RECORD lists its files: an
    # editable install's RECORD doesn't, and its code changes aren't updates.
    if package.parent != path.parent.parent or not any(f.parts[:1] == ("llm_hub",) for f in files):
        return None
    return path


def _stamp(path: Path) -> tuple | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return (st.st_ino, st.st_size, st.st_mtime_ns)


def _digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


@dataclass
class Build:
    """The build a process started with. `changed()` says whether the installed one differs now."""

    path: Path | None
    digest: str | None
    stamp: tuple | None = None
    _stale: bool = field(default=False, repr=False)

    @classmethod
    def at_start(cls, path: Path | None = None) -> "Build":
        path = path if path is not None else record_path()
        if path is None:
            return cls(None, None)
        return cls(path, _digest(path), _stamp(path))

    def changed(self) -> bool:
        """True once the installed build differs from the one loaded at start (and from then on). A RECORD that
        is missing, mid-reinstall, counts as changed for that call only. Never raises."""
        if self.path is None or self.digest is None:
            return False
        if self._stale:
            return True
        stamp = _stamp(self.path)
        if stamp == self.stamp:
            return False
        digest = _digest(self.path)
        if digest is None:
            return True  # being replaced right now
        if digest != self.digest:
            self._stale = True
            return True
        self.stamp = stamp  # touched, same files
        return False


def started_at() -> float | None:
    """When the installed build was written (its RECORD's mtime), for telling running servers that predate it."""
    path = record_path()
    try:
        return path.stat().st_mtime if path else None
    except OSError:
        return None


def install_record_for(exe: str) -> Path | None:
    """The RECORD of the LLM Hub installed beside an `llm-hub` executable (a uv tool's bin/llm-hub), found without
    importing it: <tool>/lib/python*/site-packages/llm_hub-*.dist-info/RECORD."""
    real = Path(os.path.realpath(exe))
    root = real.parent.parent
    for record in sorted(root.glob("lib/python*/site-packages/llm_hub-*.dist-info/RECORD")):
        return record
    return None
