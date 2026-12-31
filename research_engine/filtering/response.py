r"""Frequency response of a chain of linear filters, computed from the designs themselves.

For steps in series the responses multiply and the group delays add:

.. math:: H(f) = \prod_i H_i(f), \qquad \tau(f) = \sum_i \tau_i(f)

Every quantity describes what the chosen processing mode does to a signal. A zero-phase filter
therefore appears with its squared magnitude and without phase.

**Grid.** A uniform grid misses narrow notches and very low cutoffs. Points are placed uniformly,
logarithmically towards 0 Hz, and densely around every frequency that a design refers to. The
notch frequencies themselves are included, so that their true depth is seen.

**Phase.** An angle is known only up to multiples of 360 degrees. Choosing the multiple by the
smallest jump between neighbours fails for long causal filters, whose phase turns more than half
a circle between two points. Here the group delay, :math:`\tau = -d\varphi/d\omega`, predicts the
change from point to point, and the multiple nearest to the prediction is taken. The multiple of
the whole curve is fixed in the passband, where the delay is shortest: there the phase must be
:math:`-\omega\tau` plus less than half a turn.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import brentq

from ..core import Algorithm, DesignFacts, FloatArray, check_sampling_frequency

#: Below this gain a frequency counts as removed. Its phase and delay have no meaning.
REMOVED = 1e-10
_HALF_POWER = math.sqrt(0.5)
#: The QRS complex has most of its power here, so a delay that varies in this band deforms it.
QRS_BAND_HZ = (5.0, 15.0)

Step = tuple[Algorithm, Mapping[str, Any]]


@dataclass(frozen=True)
class StepDesign:
    """Design of one step in a chain."""

    name: str
    facts: DesignFacts


@dataclass(frozen=True)
class ResponseAnalysis:
    """Effective response of a chain. Frequencies in Hz, delays in milliseconds."""

    frequencies: FloatArray
    response: NDArray[np.complex128]
    magnitude_db: FloatArray
    #: NaN where the frequency is removed completely.
    phase_deg: FloatArray
    group_delay_ms: FloatArray | None
    designs: list[StepDesign]
    #: Measured on the response, not copied from the design.
    half_power_hz: list[float] = field(default_factory=list)
    peak_gain_db: float = 0.0
    qrs_delay_ms: float | None = None
    qrs_delay_variation_ms: float | None = None


def frequency_grid(fs: float, designs: Sequence[DesignFacts], points: int = 1024) -> FloatArray:
    """Frequencies strictly between 0 and Nyquist at which the response is shown."""
    nyquist = fs / 2
    marks = sorted({mark.frequency_hz for facts in designs for mark in facts.marks})
    lowest = min([0.01, *(mark / 20 for mark in marks)])
    parts = [
        (np.arange(points) + 0.5) * nyquist / points,
        np.geomspace(lowest, nyquist * (1 - 1e-6), 300),
        np.asarray(marks, dtype=np.float64),
    ]
    for mark in marks:
        offsets = mark * np.geomspace(1e-6, 0.3, 80)
        parts += [mark - offsets, mark + offsets]
    grid = np.unique(np.concatenate(parts))
    return grid[(grid > 0) & (grid < nyquist)]


def chain_response(
    steps: Sequence[Step], fs: float, frequencies: FloatArray
) -> NDArray[np.complex128] | None:
    """Product of the responses, or ``None`` if one step has none."""
    total = np.ones(np.size(frequencies), dtype=np.complex128)
    for algorithm, params in steps:
        response = algorithm.frequency_response(params, fs, frequencies)
        if response is None:
            return None
        total = total * response
    return total


def chain_group_delay(
    steps: Sequence[Step], fs: float, frequencies: FloatArray
) -> FloatArray | None:
    """Sum of the group delays in samples, or ``None`` if one step does not state its delay."""
    total = np.zeros(np.size(frequencies))
    for algorithm, params in steps:
        delay = algorithm.group_delay(params, fs, frequencies)
        if delay is None:
            return None
        total = total + delay
    return total


def unwrap_phase(
    response: NDArray[np.complex128], frequencies: FloatArray, fs: float,
    group_delay: FloatArray | None,
) -> FloatArray:
    """Continuous phase in radians. NaN where the gain vanishes.

    ``group_delay`` in samples guides the unwrapping. Without it the smallest jumps are taken.
    """
    phase = np.full(response.size, np.nan)
    known = np.abs(response) > REMOVED
    if group_delay is not None:
        known &= np.isfinite(group_delay)
    if not known.any():
        return phase
    angle = np.angle(response[known])
    if group_delay is None:
        phase[known] = np.unwrap(angle)
        return phase
    omega, delay = 2 * np.pi * frequencies[known] / fs, group_delay[known]
    predicted = np.concatenate(
        ([0.0], np.cumsum(-0.5 * (delay[1:] + delay[:-1]) * np.diff(omega))))
    residue = np.unwrap(angle - predicted)
    curve = residue + predicted
    gain = np.abs(response[known])
    passed = np.flatnonzero(gain >= gain.max() * 10 ** (-0.01 / 20))
    anchor = passed[np.argmin(np.abs(delay[passed] * omega[passed]))]
    turns = np.rint((-delay[anchor] * omega[anchor] - curve[anchor]) / (2 * np.pi))
    phase[known] = curve + 2 * np.pi * turns
    return phase


def half_power_edges(steps: Sequence[Step], fs: float, frequencies: FloatArray,
                     response: NDArray[np.complex128]) -> list[float]:
    """Frequencies at which the effective gain crosses -3 dB, refined to the root."""

    def excess(frequency: float) -> float:
        value = chain_response(steps, fs, np.array([frequency]))
        assert value is not None
        return float(np.abs(value[0])) - _HALF_POWER

    above = np.abs(response) > _HALF_POWER
    crossings = np.flatnonzero(above[1:] != above[:-1])
    return [float(brentq(excess, frequencies[i], frequencies[i + 1], xtol=1e-10))
            for i in crossings[:40]]


def analyse_response(steps: Sequence[Step], fs: float) -> ResponseAnalysis | None:
    """Analyse a chain, or return ``None`` if a step is not linear and time-invariant."""
    fs = check_sampling_frequency(fs)
    designs: list[StepDesign] = []
    for algorithm, params in steps:
        facts = algorithm.design_facts(params, fs)
        if facts is not None:
            designs.append(StepDesign(algorithm.name, facts))
    frequencies = frequency_grid(fs, [item.facts for item in designs])
    response = chain_response(steps, fs, frequencies)
    if response is None:
        return None
    delay = chain_group_delay(steps, fs, frequencies)
    magnitude = np.abs(response)
    with np.errstate(divide="ignore"):
        decibel = 20 * np.log10(magnitude)
    qrs_delay = variation = None
    if delay is not None and fs / 2 > QRS_BAND_HZ[1]:
        inside = (frequencies >= QRS_BAND_HZ[0]) & (frequencies <= QRS_BAND_HZ[1])
        values = delay[inside & (magnitude > REMOVED)]
        values = values[np.isfinite(values)]
        if values.size:
            qrs_delay = 1e3 * float(np.median(values)) / fs
            variation = 1e3 * float(np.ptp(values)) / fs
    return ResponseAnalysis(
        frequencies, response, decibel,
        np.degrees(unwrap_phase(response, frequencies, fs, delay)),
        None if delay is None else 1e3 * delay / fs,
        designs,
        half_power_edges(steps, fs, frequencies, response),
        float(decibel.max()),
        qrs_delay, variation,
    )
