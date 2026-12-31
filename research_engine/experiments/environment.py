"""Capture of the software environment that produced a result."""

from __future__ import annotations

import hashlib
import platform
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from .. import __version__

_PACKAGES = ("numpy", "scipy", "pandas", "PyWavelets", "wfdb", "scikit-learn", "pydantic")


@lru_cache(maxsize=1)
def source_digest() -> str:
    """SHA-256 over the engine source as loaded at start-up.

    A version number only changes when somebody remembers to change it. This digest changes
    whenever any engine file, including a plugin, is edited.
    """
    root = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def environment() -> dict[str, str]:
    """Versions that can influence numerical results."""
    details = {
        "research_engine": __version__,
        "source_digest": source_digest(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
    }
    for package in _PACKAGES:
        try:
            details[package] = version(package)
        except PackageNotFoundError:
            details[package] = "not installed"
    return details
