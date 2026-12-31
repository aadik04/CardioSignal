r"""Division into overlapping segments and their joining without discontinuities.

Every segment ``j`` has a weight :math:`h_j[n]` that is 1 in its middle and rises and falls as
:math:`\sin^2` and :math:`\cos^2` where it overlaps its neighbours, so that

.. math:: \sum_j h_j[n] = 1 \quad\text{for every sample.}

If :math:`y_j` is the processed version belonging to segment ``j``, the result is

.. math:: y[n] = x[n] + \sum_{j \text{ processed}} h_j[n]\,(y_j[n] - x[n]).

Where neighbours are treated alike, the weights add up to one and leave no trace. Where the
treatment changes, the correction :math:`c = y_j - x` fades in or out over the overlap of ``O``
samples. The slope that the fade itself adds is at most :math:`\tfrac{\pi}{2O}\max|c|` per sample.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np

from ..core import FloatArray


@dataclass(frozen=True)
class Segmentation:
    """Half-open sample ranges that cover the signal, and the length of their overlap."""

    n: int
    bounds: tuple[tuple[int, int], ...]
    overlap: int

    def weight(self, index: int) -> FloatArray:
        """Weight of a segment within its bounds."""
        start, stop = self.bounds[index]
        weight = np.ones(stop - start)
        if self.overlap:
            rise = np.sin(0.5 * np.pi * (np.arange(self.overlap) + 0.5) / self.overlap) ** 2
            if index > 0:
                weight[: self.overlap] = rise
            if index < len(self.bounds) - 1:
                weight[-self.overlap :] = 1.0 - rise
        return weight

    def gate(self, active: Sequence[bool]) -> FloatArray:
        """Sum of the weights of the active segments: 1 inside them, 0 outside, smooth between."""
        gate = np.zeros(self.n)
        for index, ((start, stop), on) in enumerate(zip(self.bounds, active, strict=True)):
            if on:
                gate[start:stop] += self.weight(index)
        return gate

    def join(
        self, x: FloatArray, active: Sequence[bool], process: Callable[[int], FloatArray]
    ) -> FloatArray:
        """Replace the active segments of ``x``. ``process(j)`` returns the new samples of one."""
        result = x.copy()
        for index, ((start, stop), on) in enumerate(zip(self.bounds, active, strict=True)):
            if on:
                result[start:stop] += self.weight(index) * (process(index) - x[start:stop])
        return result


def segment_signal(n: int, length: int, overlap: int) -> Segmentation:
    """Cover ``n`` samples with segments of about equal length, at least ``length`` samples.

    The overlap is exact. The length is increased as far as needed for the last segment to end
    with the signal, because a short remainder could not be judged. A signal that is shorter than
    ``length`` forms one segment.
    """
    if not 0 <= 2 * overlap <= length:
        raise ValueError("the overlap must not exceed half of the segment length")
    count = max(1, (n - overlap) // (length - overlap))
    step = (n - overlap) / count
    starts = [round(index * step) for index in range(count + 1)]
    return Segmentation(
        n, tuple((starts[index], starts[index + 1] + overlap) for index in range(count)),
        overlap if count > 1 else 0,
    )
