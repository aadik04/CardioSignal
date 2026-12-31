"""Design checks and application modes shared by the linear time-invariant filters."""

from __future__ import annotations

import math
from functools import lru_cache
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy import signal as sps

from ..core import (
    FloatArray,
    InvalidParameterError,
    NumericalInstabilityError,
    ParameterSpec,
    ProcessingResult,
)

BAND_TYPES = ("lowpass", "highpass", "bandpass", "bandstop")
#: Rounding errors above this share of the output are reported.
REPORTED_ROUNDING = 1e-6
#: Above this share, rounding errors are visible in a waveform and the result is refused.
LARGEST_ROUNDING = 1e-3
#: Level to which the start-up transient must decay before it is considered settled (-60 dB).
SETTLING_LEVEL = 1e-3

MODE = ParameterSpec(
    "mode", "Processing mode", "choice", "zero_phase",
    "zero_phase filters forward and backward: no phase distortion, but the magnitude response is "
    "applied twice and future samples are needed, so it is offline only. causal filters once, "
    "forward, as a real-time system would, with phase distortion and delay.",
    choices=("zero_phase", "causal"),
)

BAND = ParameterSpec("band", "Response type", "choice", "bandpass", "Band to keep or remove.",
                     choices=BAND_TYPES)
LOW = ParameterSpec(
    "low_hz", "Lower cutoff", "float", 0.5,
    "Lower band edge. Used by high-pass, band-pass and band-stop responses.", "Hz",
    minimum=0.0, exclusive_minimum=True,
    visible_when={"band": ("highpass", "bandpass", "bandstop")},
)
HIGH = ParameterSpec(
    "high_hz", "Upper cutoff", "float", 40.0,
    "Upper band edge. Used by low-pass, band-pass and band-stop responses.", "Hz",
    minimum=0.0, exclusive_minimum=True,
    visible_when={"band": ("lowpass", "bandpass", "bandstop")},
)


def critical_frequencies(params: dict[str, Any], fs: float) -> float | list[float]:
    """Return the cutoff(s) for the chosen band after checking them against Nyquist."""
    nyquist = fs / 2
    band, low, high = params["band"], params["low_hz"], params["high_hz"]
    used = {"lowpass": [high], "highpass": [low]}.get(band, [low, high])
    for value in used:
        if not 0 < value < nyquist:
            raise InvalidParameterError(
                f"Cutoff {value:g} Hz must lie between 0 and the Nyquist frequency "
                f"({nyquist:g} Hz at fs = {fs:g} Hz)."
            )
    if len(used) == 2 and low >= high:
        raise InvalidParameterError(
            f"The lower cutoff ({low:g} Hz) must be below the upper cutoff ({high:g} Hz)."
        )
    return used[0] if len(used) == 1 else used


def largest_pole_radius(sos: FloatArray) -> float:
    """Largest pole magnitude over all second-order sections."""
    radius = 0.0
    for section in sos:
        poles = np.roots(np.trim_zeros(section[3:], "b"))
        if poles.size:
            radius = max(radius, float(np.max(np.abs(poles))))
    return radius


def settling_samples(sos: FloatArray) -> int:
    """Samples for the slowest mode to decay to 0.1 %. Raises for unstable designs."""
    radius = largest_pole_radius(sos)
    if not math.isfinite(radius) or radius >= 1.0:
        raise NumericalInstabilityError(
            f"The design is unstable (largest pole magnitude {radius:.9f}). Lower the order or "
            "move the cutoff away from 0 Hz and from the Nyquist frequency."
        )
    try:
        sps.sosfilt_zi(sos)
    except ValueError as error:
        raise NumericalInstabilityError(
            "A cutoff is so close to 0 Hz that double precision cannot tell the pole from a pure "
            "integrator. Raise the cutoff."
        ) from error
    if radius < 1e-6:
        return sos.shape[0] * 2
    return math.ceil(math.log(SETTLING_LEVEL) / math.log(radius))


def rounding_share(sos: FloatArray) -> float:
    """Share of the output that consists of rounding errors, measured with a noise signal.

    A cascade is linear, so three times the input must give three times the output. In double
    precision the two differ by rounding errors, which are the size of those in the output itself.
    They matter when one section amplifies what the next ones remove again, as in band-stop
    filters of high order with a wide stopband. The frequency response does not show it.
    """
    x = np.random.default_rng(0).standard_normal(4096)
    # Overflow is what this test looks for. It ends in a share that is not finite.
    with np.errstate(over="ignore", invalid="ignore"):
        y = sps.sosfilt(sos, x)
        largest = float(np.max(np.abs(y)))
        difference = float(np.max(np.abs(sps.sosfilt(sos, 3.0 * x) / 3.0 - y)))
    if not math.isfinite(difference):
        return math.inf
    return difference / largest if largest > 0 else 0.0


@lru_cache(maxsize=256)
def _known_share(sections: bytes) -> float:
    """The share per design. The warm-up run fills this, so processing times do not include it."""
    return rounding_share(np.frombuffer(sections, dtype=np.float64).reshape(-1, 6).copy())


def _check_rounding(sos: FloatArray) -> list[str]:
    """Refuse a design whose output would be dominated by rounding, and report a reduced one."""
    share = _known_share(np.ascontiguousarray(sos, dtype=np.float64).tobytes())
    if share > LARGEST_ROUNDING:
        raise NumericalInstabilityError(
            "The filter cannot be computed in double precision: rounding errors reach "
            f"{100 * min(share, 1.0):.2g} % of the output. Lower the order or move the cutoffs "
            "closer together."
        )
    if share > REPORTED_ROUNDING:
        return [f"Rounding errors reach about {share:.0e} of the output, because of the high "
                "order and the wide band. A lower order is more accurate."]
    return []


def apply_sos(x: FloatArray, sos: FloatArray, fs: float, mode: str) -> ProcessingResult:
    """Apply a second-order-section cascade in the chosen mode.

    Both modes are linear in ``x``, including the treatment of the ends.

    * ``zero_phase``: :func:`scipy.signal.sosfiltfilt` with odd extension. The padding covers
      the settling time where the segment is long enough; SciPy's default padding is far too
      short for sub-hertz high-pass filters.
    * ``causal``: :func:`scipy.signal.sosfilt`. The state starts as if the input had always
      equalled its first sample, which avoids a step response at the start.
    """
    settle = settling_samples(sos)
    warnings = _check_rounding(sos)
    if settle >= x.size:
        warnings.append(
            f"The filter needs {settle / fs:.2f} s to settle but the segment lasts only "
            f"{x.size / fs:.2f} s. The whole output is affected by boundary effects."
        )
    diagnostics = {
        "largest_pole_radius": largest_pole_radius(sos),
        "settling_time_s": settle / fs,
    }
    if mode == "zero_phase":
        default = 3 * (2 * sos.shape[0] + 1)
        padlen = min(x.size - 1, max(default, settle))
        output = sps.sosfiltfilt(sos, x, padtype="odd", padlen=padlen)
        diagnostics["padding_s"] = padlen / fs
        diagnostics["boundary"] = "odd extension at both ends"
        return ProcessingResult(
            output, "offline_zero_phase", diagnostics=diagnostics, warnings=warnings,
            delay_samples=0.0, transient_samples=settle,
        )
    state = sps.sosfilt_zi(sos) * x[0]
    output, _ = sps.sosfilt(sos, x, zi=state)
    diagnostics["boundary"] = "starts as if the first sample had always been present"
    return ProcessingResult(
        output, "causal", diagnostics=diagnostics, warnings=warnings,
        delay_samples=None, transient_samples=settle,
    )


def sos_group_delay(sos: FloatArray, fs: float, frequencies: FloatArray) -> FloatArray:
    r"""Group delay of a cascade in samples for one causal pass.

    With :math:`C(\omega) = \sum_k c_k e^{-j\omega k}`, a polynomial contributes
    :math:`\operatorname{Re}\{\sum_k k c_k e^{-j\omega k} / C(\omega)\}`. Numerators add,
    denominators subtract. The result is NaN where a numerator is zero.
    """
    omega = 2 * np.pi * np.asarray(frequencies, dtype=np.float64) / fs
    powers = np.exp(-1j * np.outer(omega, np.arange(3)))
    total = np.zeros(omega.size)
    for section in sos:
        for coefficients, sign in ((section[:3], 1.0), (section[3:], -1.0)):
            value = powers @ coefficients
            zero = np.abs(value) < 1e-13 * np.sum(np.abs(coefficients))
            slope = powers @ (np.arange(3) * coefficients)
            total += sign * np.where(zero, np.nan, (slope / np.where(zero, 1.0, value)).real)
    return total


def sos_response(
    sos: FloatArray, fs: float, frequencies: FloatArray, mode: str
) -> NDArray[np.complex128]:
    """Effective response: ``H`` when causal, ``|H|^2`` when filtered forward and backward."""
    _, h = sps.sosfreqz(sos, worN=np.asarray(frequencies, dtype=np.float64), fs=fs)
    h = np.asarray(h, dtype=np.complex128)
    return (np.abs(h) ** 2).astype(np.complex128) if mode == "zero_phase" else h
