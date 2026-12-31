"""Display decimation. Never used for computation."""

from __future__ import annotations

import itertools

import numpy as np

from ..core import FloatArray, IntArray, InvalidParameterError


def minmax_indices(x: FloatArray, max_points: int) -> IntArray:
    """Indices of a min-max envelope with at most ``max_points`` samples.

    Each bucket contributes its smallest and largest sample at their true positions, so no peak
    is lost and every plotted point is a real sample. Plain subsampling would drop R peaks.
    """
    if max_points < 4:
        raise InvalidParameterError("At least four display points are needed.")
    if x.size <= max_points:
        return np.arange(x.size, dtype=np.int64)
    edges = np.linspace(0, x.size, max_points // 2 + 1).astype(np.int64)
    chosen: list[int] = []
    for start, stop in itertools.pairwise(edges):
        block = x[start:stop]
        finite = np.isfinite(block)
        if not finite.any():
            chosen.append(int(start))  # keep one NaN so the gap stays visible
            continue
        low = int(start) + int(np.argmin(np.where(finite, block, np.inf)))
        high = int(start) + int(np.argmax(np.where(finite, block, -np.inf)))
        chosen.extend(sorted({low, high}))
    return np.asarray(chosen, dtype=np.int64)
