"""The no-processing control."""

from __future__ import annotations

import numpy as np

from ..core import ALGORITHMS, Algorithm, AlgorithmDoc, ProcessingResult


@ALGORITHMS.register
class Identity(Algorithm):
    id = "identity"
    name = "No processing (control)"
    category = "Control"
    linear = True
    doc = AlgorithmDoc(
        principle="Returns the input unchanged. A method that does not beat this control on a "
                  "metric has made the signal worse in that respect.",
        formula=r"y[n] = x[n]",
        inputs="Any signal.",
        assumptions=(),
        limitations=("Not a denoising method.",),
        implementation="Copy of the input.",
    )

    def _apply(self, x, fs, params, reference):
        return ProcessingResult(x, "causal", delay_samples=0.0)

    def frequency_response(self, params, fs, frequencies):
        self.resolve(params)
        return np.ones(np.size(frequencies), dtype=np.complex128)

    def group_delay(self, params, fs, frequencies):
        return np.zeros(np.size(frequencies))
