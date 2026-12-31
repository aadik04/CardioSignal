"""Explicit handling of missing samples."""

from __future__ import annotations

from typing import Literal

import numpy as np

from ..core import FloatArray, InvalidSignalError, count

MissingPolicy = Literal["reject", "interpolate"]


def missing_runs(x: FloatArray) -> list[tuple[int, int]]:
    """Half-open index ranges of consecutive NaN samples."""
    bad = np.isnan(x).astype(np.int8)
    edges = np.diff(np.concatenate(([0], bad, [0])))
    return list(
        zip(np.flatnonzero(edges == 1).tolist(), np.flatnonzero(edges == -1).tolist(), strict=True)
    )


def handle_missing(
    x: FloatArray, fs: float, policy: MissingPolicy = "reject", max_gap_s: float = 0.05
) -> tuple[FloatArray, int]:
    """Return ``(signal, number of filled samples)``.

    ``reject`` raises if any sample is missing. ``interpolate`` fills interior gaps no longer
    than ``max_gap_s`` linearly. Longer gaps and gaps at either end always raise, because
    filling them would invent waveform.
    """
    runs = missing_runs(x)
    if not runs:
        return x.copy(), 0
    total = sum(stop - start for start, stop in runs)
    if policy == "reject":
        raise InvalidSignalError(
            f"The segment has {count(total, 'missing sample')} in {count(len(runs), 'gap')}, "
            f"starting at {runs[0][0] / fs:.3f} s. Select another segment or enable interpolation."
        )
    for start, stop in runs:
        if start == 0 or stop == x.size:
            raise InvalidSignalError("Missing samples at the edge of a segment are never filled.")
        if (stop - start) / fs > max_gap_s:
            raise InvalidSignalError(
                f"The gap at {start / fs:.3f} s lasts {(stop - start) / fs:.3f} s, longer than the "
                f"{max_gap_s:g} s limit for interpolation."
            )
    filled = x.copy()
    bad = np.isnan(x)
    index = np.arange(x.size)
    filled[bad] = np.interp(index[bad], index[~bad], x[~bad])
    return filled, total
