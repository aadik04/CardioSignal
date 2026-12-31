r"""Changes of P wave, QRS complex, ST level and T wave, measured on the average beat.

Noise makes single beats unsuitable for measuring small waves. Here all normal beats of the
evaluation window are aligned and their sample-by-sample **median** is taken, once for the
reference and once for the signal under test, *at the same positions*. Random residual noise
falls roughly with the square root of the number of beats, so what remains is the change that a
method makes to every beat: its systematic distortion.

Definitions, all on the average beat with time counted from the R peak:

* **Isoelectric level**: median from 80 to 50 ms before the R peak (the PR segment). Amplitudes
  are measured from it, as a reader of an ECG would, and not from zero.
* **R peak**: the largest deflection within 60 ms, in the direction that dominates the reference.
  A parabola through the three highest samples locates it between samples.
* **QRS width**: full width of that deflection at half its height. This is *not* the QRS duration
  from onset to offset, which needs a delineator, but it is defined exactly and it reacts to
  smoothing in the same way.
* **P and T wave**: the largest deflection from the isoelectric level in the interval where the
  wave is expected, after a parabola has been fitted to every 40 ms of both average beats
  (Savitzky-Golay). Without it the largest value would mostly be a noise peak, and noise would
  look like a growing wave. A wave that does not stand out in the reference is reported as absent,
  and one that is as small as the remaining noise of the output is not measured.
* **ST level**: median from 80 to 100 ms after the R peak.

A constant delay of the whole output is removed first, since it is reported on its own. Times of
the P and T waves count from the R peak *of the same signal*, so they measure a deformation of
the beat and are not affected by a pure delay.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from scipy import signal as sps

from ..core import FloatArray, IntArray

#: Fewer beats do not average out noise.
MINIMUM_BEATS = 3
#: Below this mean interval (above 100 beats per minute) the T wave of one beat runs into the P
#: wave of the next, and neither can be measured on its own.
MINIMUM_RR_S = 0.6

_ISOELECTRIC_S = (-0.080, -0.050)
_ST_S = (0.080, 0.100)
_QRS_S = 0.060
_P_S = (-0.250, -0.080)
_T_S = (0.120, 0.500)
_PRE_S, _POST_S = 0.32, 0.56
#: A wave counts as present in the reference if it exceeds this share of the R amplitude and
#: three standard errors of the average beat.
_PRESENT = 0.02
_STANDARD_ERRORS = 3.0
#: Largest standard error of the average output, as a share of the wave, at which it is measured.
_MEASURABLE = 0.25
#: Below this share of its former height the position of a wave is no longer meaningful.
_LOCATABLE = 0.25
#: Correlation of the QRS complexes below which output and reference cannot be matched.
_MATCHED = 0.5

SHAPE_METRICS = (
    "r_shift_ms", "r_amplitude_change_percent", "qrs_width_change_ms",
    "p_amplitude_change_percent", "p_shift_ms",
    "t_amplitude_change_percent", "t_shift_ms", "st_level_change",
)


@dataclass(frozen=True)
class AverageBeat:
    """Median of aligned beats. ``time_s`` counts from the aligned R peak of the reference."""

    time_s: FloatArray
    values: FloatArray
    #: Standard error of the median, estimated from the spread between beats.
    standard_error: FloatArray
    beats: int

    def isoelectric_level(self) -> float:
        """Median of the PR segment, 80 to 50 ms before the R peak."""
        return float(np.median(self.values[_between(self.time_s, _ISOELECTRIC_S)]))


@dataclass(frozen=True)
class Wave:
    amplitude: float
    time_s: float


def _aligned(reference: FloatArray, fs: float, beats: IntArray) -> IntArray:
    """Move every beat to the peak of its dominant deflection within 50 ms.

    Annotations are often a few samples off. The direction of the deflection is decided once for
    all beats, so that neighbouring beats are not aligned to opposite waves.
    """
    half = round(0.05 * fs)
    beats = beats[(beats >= half) & (beats + half < reference.size)]
    if not beats.size:
        return beats
    windows = reference[beats[:, None] + np.arange(-half, half + 1)]
    windows = windows - np.median(windows, axis=1, keepdims=True)
    centre = np.median(windows, axis=0)
    sign = 1.0 if centre.max() >= -centre.min() else -1.0
    return beats - half + np.argmax(sign * windows, axis=1)


def average_beat(x: FloatArray, fs: float, positions: IntArray) -> AverageBeat | None:
    """Average of ``x`` around ``positions``, or ``None`` with too few complete beats."""
    before, after = round(_PRE_S * fs), round(_POST_S * fs)
    inside = positions[(positions >= before) & (positions + after < x.size)]
    if inside.size < MINIMUM_BEATS:
        return None
    offsets = np.arange(-before, after + 1)
    windows = x[inside[:, None] + offsets]
    values = np.median(windows, axis=0)
    spread = 1.4826 * np.median(np.abs(windows - values), axis=0)
    # The median of n normal values has 1.2533 times the standard error of their mean.
    error = 1.2533 * spread / math.sqrt(inside.size)
    return AverageBeat(offsets / fs, values, error, int(inside.size))


def _between(time: FloatArray, interval: tuple[float, float]) -> np.ndarray:
    return (time >= interval[0] - 1e-9) & (time <= interval[1] + 1e-9)


def _peak(time: FloatArray, y: FloatArray, inside: np.ndarray, sign: float) -> tuple[Wave, bool]:
    """Extremum of ``sign * y`` in a range, refined by a parabola, and whether it is a peak."""
    indices = np.flatnonzero(inside)
    k = int(indices[np.argmax(sign * y[indices])])
    if k in (0, y.size - 1) or sign * y[k] < max(sign * y[k - 1], sign * y[k + 1]):
        return Wave(float(y[k]), float(time[k])), False
    a, b, c = y[k - 1], y[k], y[k + 1]
    curvature = a - 2 * b + c
    shift = 0.0 if curvature == 0 else 0.5 * (a - c) / curvature
    step = time[1] - time[0]
    return Wave(float(b - 0.25 * (a - c) * shift), float(time[k] + shift * step)), True


def _half_width(time: FloatArray, y: FloatArray, peak: Wave) -> float | None:
    """Full width at half height around ``peak``, with linear interpolation between samples."""
    z = y / peak.amplitude - 0.5
    k = int(np.argmin(np.abs(time - peak.time_s)))
    if z[k] <= 0:
        return None
    below = np.flatnonzero(z <= 0)
    left, right = below[below < k], below[below > k]
    if not left.size or not right.size:
        return None
    i, j = int(left[-1]), int(right[0])
    step = time[1] - time[0]
    start = time[i] + step * -z[i] / (z[i + 1] - z[i])
    end = time[j - 1] + step * z[j - 1] / (z[j - 1] - z[j])
    return float(end - start)


def _smooth(y: FloatArray, fs: float) -> FloatArray:
    """Least-squares parabola over 40 ms, evaluated at its centre. For P and T waves only."""
    length = 2 * round(0.020 * fs) + 1
    return sps.savgol_filter(y, length, 2) if length >= 5 else y


@dataclass(frozen=True)
class BeatComparison:
    """Average beats of reference and test, and what differs between them."""

    reference: AverageBeat
    test: AverageBeat
    #: Metric name to value. Amplitude changes in percent, times in ms, ST level in signal units.
    values: dict[str, float]
    unavailable: dict[str, str]


def compare_average_beats(
    reference: FloatArray, test: FloatArray, fs: float, beats: IntArray | None, lag: int
) -> BeatComparison | str:
    """Compare the average normal beat. Returns the reason if no average can be formed.

    ``lag`` is the delay of ``test`` in samples, which is removed before comparing.
    """
    if beats is None or not beats.size:
        return "Requires annotations of normal beats inside the evaluation window."
    positions = _aligned(reference, fs, beats)
    # Use the same beats for both signals: those that are complete in each of them.
    before, after = round(_PRE_S * fs), round(_POST_S * fs)
    first, last = max(before, before - lag), min(reference.size, test.size - lag) - after
    positions = positions[(positions >= first) & (positions < last)]
    original = average_beat(reference, fs, positions)
    changed = average_beat(test, fs, positions + lag)
    if original is None or changed is None:
        return f"Requires at least {MINIMUM_BEATS} complete normal beats inside the window."

    time = original.time_s
    if not _between(time, _ISOELECTRIC_S).any() or round(_QRS_S * fs) < 2:
        return "The sampling frequency is too low to measure waves."
    s = original.values - original.isoelectric_level()
    y = changed.values - changed.isoelectric_level()
    qrs = _between(time, (-_QRS_S, _QRS_S))
    a, b = s[qrs] - s[qrs].mean(), y[qrs] - y[qrs].mean()
    energy = math.sqrt(float(np.sum(a**2) * np.sum(b**2)))
    if energy == 0 or float(np.sum(a * b)) / energy < _MATCHED:
        return ("The QRS complexes of output and reference do not match, for example because the "
                "delay exceeds 500 ms. Changes of single waves would be meaningless.")

    values: dict[str, float] = {}
    missing: dict[str, str] = {}
    sign = 1.0 if s[qrs].max() >= -s[qrs].min() else -1.0
    r, _ = _peak(time, s, qrs, sign)
    r_test, _ = _peak(time, y, qrs, sign)
    values["r_shift_ms"] = 1e3 * (r_test.time_s - r.time_s + lag / fs)
    values["r_amplitude_change_percent"] = 100 * (r_test.amplitude / r.amplitude - 1)
    widths = _half_width(time, s, r), _half_width(time, y, r_test)
    if widths[0] is None or widths[1] is None:
        missing["qrs_width_change_ms"] = "The QRS deflection does not fall to half its height."
    else:
        values["qrs_width_change_ms"] = 1e3 * (widths[1] - widths[0])
    st = _between(time, _ST_S)
    values["st_level_change"] = float(np.median(y[st]) - np.median(s[st]))

    # The slow waves are measured on smoothed curves, the R peak position on the original ones.
    s, y = _smooth(s, fs), _smooth(y, fs)
    rr = float(np.median(np.diff(np.sort(beats)))) / fs if beats.size > 1 else math.inf
    for name, interval, label in (
        ("p", (max(_P_S[0], 0.35 - rr), _P_S[1]), "P"),
        ("t", (_T_S[0], min(_T_S[1], rr - 0.25)), "T"),
    ):
        amplitude, shift = f"{name}_amplitude_change_percent", f"{name}_shift_ms"
        if rr < MINIMUM_RR_S:
            reason = (f"Above {60 / MINIMUM_RR_S:.0f} beats per minute the T wave and the next P "
                      "wave are not separate.")
            missing |= {amplitude: reason, shift: reason}
            continue
        inside = _between(time, interval)
        direction = 1.0 if s[inside].max() >= -s[inside].min() else -1.0
        wave, distinct = _peak(time, s, inside, direction)
        error = float(np.median(original.standard_error[inside]))
        if not distinct or abs(wave.amplitude) < max(_PRESENT * abs(r.amplitude),
                                                     _STANDARD_ERRORS * error):
            reason = f"The reference has no distinct {label} wave."
            missing |= {amplitude: reason, shift: reason}
            continue
        noise = float(np.median(changed.standard_error[inside]))
        if noise > _MEASURABLE * abs(wave.amplitude):
            reason = f"The output is too noisy to measure the {label} wave, even on average."
            missing |= {amplitude: reason, shift: reason}
            continue
        near = inside & (np.abs(time - wave.time_s) <= 0.06)
        found, still_distinct = _peak(time, y, near, direction)
        ratio = found.amplitude / wave.amplitude
        values[amplitude] = 100 * (ratio - 1)
        if still_distinct and ratio >= _LOCATABLE:
            values[shift] = 1e3 * ((found.time_s - r_test.time_s) - (wave.time_s - r.time_s))
        else:
            missing[shift] = f"The {label} wave of the output has no distinct peak."
    return BeatComparison(original, changed, values, missing)
