"""Template for a new algorithm. Copy this file and remove the leading underscore.

The example is a centred moving average: simple, linear and easy to verify by hand.
"""

from __future__ import annotations

import numpy as np

from research_engine.core import (
    ALGORITHMS,
    Algorithm,
    AlgorithmDoc,
    InvalidParameterError,
    ParameterSpec,
    ProcessingResult,
)


@ALGORITHMS.register
class MovingAverage(Algorithm):
    id = "moving_average"
    name = "Moving average"
    category = "Plugin"
    version = "1.0.0"
    parameters = (
        ParameterSpec("width_ms", "Width", "float", 20.0, "Length of the averaging window.", "ms",
                      minimum=0.0, exclusive_minimum=True, maximum=2000.0),
    )
    doc = AlgorithmDoc(
        principle="Each sample is replaced by the mean of its neighbourhood.",
        formula=r"y[n] = \frac{1}{2K+1}\sum_{k=-K}^{K} x[n+k]",
        inputs="Uniformly sampled signal without missing values.",
        assumptions=("Noise varies faster than the signal.",),
        limitations=("Flattens the QRS complex.", "Uses future samples: offline only."),
        implementation="numpy.convolve with edge extension.",
    )

    def _half_width(self, params, fs):
        return round(params["width_ms"] * 1e-3 * fs / 2)

    def check(self, params, fs):
        if self._half_width(params, fs) < 1:
            raise InvalidParameterError("The window is shorter than three samples.")

    def _apply(self, x, fs, params, reference):
        half = self._half_width(params, fs)
        padded = np.pad(x, half, mode="edge")
        kernel = np.full(2 * half + 1, 1.0 / (2 * half + 1))
        return ProcessingResult(
            np.convolve(padded, kernel, mode="valid"), "offline_zero_phase",
            delay_samples=0.0, transient_samples=half,
        )
