"""Windowed signal-quality indicators.

These are *proxies*. Except for the SNR, which needs a clean reference, none of them measures
error. None has a threshold of its own, because no universal threshold exists: suitable values
depend on the lead, the electrodes, the sampling frequency and the purpose.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pywt
from pydantic import BaseModel, ConfigDict, Field
from scipy import ndimage, stats
from scipy import signal as sps

from ..core import (
    FloatArray,
    InvalidParameterError,
    as_signal,
    check_sampling_frequency,
    is_constant,
    is_rounding_error,
)
from ..filtering import settling_samples
from ..wavelets import mad_sigma


@dataclass(frozen=True)
class FeatureSpec:
    id: str
    name: str
    unit: str
    formula: str
    meaning: str
    #: What a changed value can reveal.
    detects: str
    #: What it cannot reliably detect, and what else changes it.
    limitation: str
    #: Fixed constants of the calculation, besides the window.
    parameters: str = "None besides the window."
    minimum_window_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


#: The baseline is what a second-order Butterworth low-pass leaves below this frequency.
BASELINE_HZ = 0.5
#: Half-width of the mains band, and the outer limit of the neighbourhood it is compared with.
MAINS_HALF_WIDTH_HZ = 1.0
MAINS_NEIGHBOUR_HZ = 5.0
#: Broadband noise is looked for above this frequency.
BROADBAND_HZ = 40.0
#: Medians over these lengths remove the QRS complex, then P and T waves, but keep steps.
STEP_MEDIANS_S = (0.2, 0.6)
#: Time over which an abrupt change of the baseline is measured.
STEP_SPAN_S = 0.2

FEATURES: dict[str, FeatureSpec] = {spec.id: spec for spec in (
    FeatureSpec("sd", "Standard deviation", "signal", r"\operatorname{sd}(x)",
                "Overall variability in the window.",
                "Strong noise of any kind, or a very small signal.",
                "Rises with noise and with genuine ECG amplitude alike."),
    FeatureSpec("peak_to_peak", "Peak-to-peak amplitude", "signal", r"\max x - \min x",
                "Full amplitude range.",
                "Large artifacts, or an unusually small ECG.",
                "Set by the single largest excursion, which may be a genuine beat."),
    FeatureSpec("missing_fraction", "Missing samples", "",
                r"\tfrac1N\,\#\{n : x[n] \text{ missing in the recording}\}",
                "Share of samples that the recording lacks and that were interpolated here.",
                "Gaps in the recording that are marked as missing.",
                "A device that writes zeros or repeats the last value leaves no trace here. The "
                "flat fraction shows that case."),
    FeatureSpec("flat_fraction", "Flat fraction", "",
                r"\tfrac1N\,\#\{n \in \text{constant runs} \ge 100\,\text{ms}\}",
                "Share of samples in stretches that do not change for at least 100 ms.",
                "Lead-off or a disconnected input.",
                "Noise on a disconnected lead hides the flat line. A coarse amplitude resolution "
                "can make a quiet ECG look flat.",
                "Shortest run 100 ms, exact repetition."),
    FeatureSpec("clipped_fraction", "Clipped fraction", "",
                r"\tfrac1N\,\#\{n \in \text{runs} \ge 3 \text{ at the segment extremes}\}",
                "Share of samples held at the largest or smallest value of the whole segment.",
                "Saturation of the amplifier or of the converter.",
                "Filtering or resampling before import removes the exact repetition it needs. "
                "Saturation at two different levels is seen only at the outer one.",
                "Shortest run 3 samples, extremes of the whole segment."),
    FeatureSpec("baseline_sd", "Baseline SD", "signal",
                r"\operatorname{sd}\bigl((h_{LP,\,0.5\,\mathrm{Hz}} * x)\bigr)",
                "Variation of the component below 0.5 Hz, extracted from the whole segment.",
                "Slow drift from breathing or changing electrode contact.",
                "Slow heart rates contribute a little power near 0.5 Hz.",
                "Butterworth low-pass, order 2, 0.5 Hz, forward and backward."),
    FeatureSpec("baseline_ratio", "Relative baseline drift", "",
                r"\frac{\operatorname{sd}(b)}{\operatorname{sd}(x-b)},\quad "
                r"b = h_{LP,\,0.5\,\mathrm{Hz}} * x",
                "Size of the drift compared with the rest of the signal, independent of units.",
                "Drift that is large next to the ECG.",
                "Strong noise in the rest of the signal hides drift. A lead with a small ECG "
                "shows larger values for the same drift.",
                "Same low-pass as for the baseline SD."),
    FeatureSpec("baseline_power_ratio", "Relative power above baseline (basSQI)", "",
                r"1 - \frac{P(0\text{–}1\,\mathrm{Hz})}{P(0\text{–}40\,\mathrm{Hz})}",
                "Near 1 when little power lies below 1 Hz.",
                "Slow drift.",
                "The mean is removed first, so a constant offset does not count. Below 60 beats "
                "per minute the heart rhythm itself lies in this band.",
                "Bands 0 to 1 Hz and 0 to 40 Hz.", 4.0),
    FeatureSpec("step_ratio", "Abrupt baseline change", "",
                r"\frac{\max_n \lvert m[n+h] - m[n-h] \rvert}{\operatorname{sd}(x-b)},\quad "
                r"m = \operatorname{med}_{0.6\,s}(\operatorname{med}_{0.2\,s}(x)),\ "
                r"h = 0.1\,\mathrm{s}",
                "Largest change of the running median within 0.2 s, compared with the signal "
                "without its baseline. Medians remove the waves of a beat but keep steps.",
                "Jumps of the level, as from electrode motion or a changing contact.",
                "Disturbances shorter than about 0.3 s disappear in the median. Wide or very "
                "frequent beats can leave a remainder that looks like a step.",
                "Medians over 0.2 s and 0.6 s, change over 0.2 s."),
    FeatureSpec("slope_ratio", "Relative steepest slope", "",
                r"\frac{\max_n \lvert x[n+1]-x[n] \rvert}"
                r"{\operatorname{med}_k \max_{n \in 1\,s\text{ block }k}"
                r"\lvert x[n+1]-x[n] \rvert}",
                "Steepest change between two samples, compared with the usual steepest change "
                "in one second of the same segment, which normally is a QRS complex.",
                "Spikes and sudden jumps that are steeper than the QRS complexes.",
                "If artifacts fill most of the segment they define what is usual. Beats of "
                "another shape can be steeper than normal ones.",
                "Blocks of 1 s over the whole segment."),
    FeatureSpec("qrs_power_ratio", "QRS band power ratio (pSQI)", "",
                r"\frac{P(5\text{–}15\,\mathrm{Hz})}{P(5\text{–}40\,\mathrm{Hz})}",
                "Concentration of power where QRS energy is expected.",
                "Broadband noise, which lowers it.",
                "Motion artifacts in the same band raise it. Wide beats change it as well.",
                "Bands 5 to 15 Hz and 5 to 40 Hz.", 2.0),
    FeatureSpec("high_frequency_ratio", "Power above 40 Hz", "",
                r"\frac{P(40\,\mathrm{Hz}\text{–}f_s/2)}{P(0.5\,\mathrm{Hz}\text{–}f_s/2)}",
                "Share of power above the main ECG band.",
                "Muscle noise and mains interference together.",
                "Depends on the sampling frequency and on filtering in the recorder. Does not "
                "tell muscle and mains apart.",
                "Band limits 0.5 Hz and 40 Hz.", 2.0),
    FeatureSpec("broadband_ratio", "Broadband power above 40 Hz", "",
                r"\frac{P(40\,\mathrm{Hz}\text{–}f_s/2 \setminus M)}"
                r"{P(0.5\,\mathrm{Hz}\text{–}f_s/2 \setminus M)},\quad "
                r"M = \textstyle\bigcup_k (k f_0 \pm 1\,\mathrm{Hz})",
                "Share of power above 40 Hz after the mains frequency and its harmonics have "
                "been left out.",
                "Muscle noise and other noise with a wide spectrum.",
                "Steep QRS complexes have power above 40 Hz too. A mains frequency that is "
                "wrongly stated or drifts by more than 1 Hz is counted as broadband noise.",
                "Band limits 0.5 Hz and 40 Hz, mains bands of 2 Hz.", 2.0),
    FeatureSpec("mains_ratio", "Mains power ratio", "",
                r"\frac{P(f_0 \pm 1\,\mathrm{Hz})}{P(0.5\,\mathrm{Hz}\text{–}f_s/2)}",
                "Share of power within 1 Hz of the mains frequency.",
                "Mains interference that is strong next to the ECG.",
                "The mains frequency must be stated correctly. Broadband noise also has power in "
                "this band.",
                "Half-width 1 Hz, stated mains frequency.", 2.0),
    FeatureSpec("mains_excess_db", "Mains peak above its surroundings", "dB",
                r"10\log_{10}\frac{\overline{S}(f_0 \pm 1\,\mathrm{Hz})}"
                r"{\overline{S}(1\,\mathrm{Hz} < |f-f_0| \le 5\,\mathrm{Hz})}",
                "Mean spectral density at the mains frequency compared with that of its "
                "neighbourhood. Near 0 dB when nothing stands out.",
                "A narrow line, which separates mains from muscle noise.",
                "Says nothing about the size of the line: it can stand out clearly and still be "
                "negligible. Strong broadband noise hides it.",
                "Line half-width 1 Hz, neighbourhood up to 5 Hz.", 2.0),
    FeatureSpec("noise_sigma", "Wavelet noise estimate", "signal",
                r"\operatorname{median}|d_1| / 0.6745",
                "Robust estimate of the white-noise SD from the finest wavelet level (db4).",
                "Noise in the top octave below the Nyquist frequency.",
                "Covers only that octave, and assumes white noise. Baseline wander is invisible "
                "to it.",
                "Wavelet db4, one level."),
    FeatureSpec("kurtosis", "Kurtosis (kSQI)", "",
                r"\operatorname{E}[(x-\mu)^4]/\sigma^4",
                "Peakedness of the amplitude distribution. Gaussian noise gives 3; a clean ECG "
                "is much higher.",
                "Noise that fills the time between the beats.",
                "Isolated spikes raise it too. Falls with increasing heart rate."),
    FeatureSpec("skewness", "Skewness (sSQI)", "", r"\operatorname{E}[(x-\mu)^3]/\sigma^3",
                "Asymmetry of the amplitude distribution.",
                "Symmetric noise, which moves it towards 0.",
                "The sign depends on the lead, so only the change is informative."),
    FeatureSpec("snr_db", "True SNR", "dB",
                r"10\log_{10}\frac{\operatorname{var}(s)}{\operatorname{var}(x - s)}",
                "Actual SNR of the window. Available only with a clean reference.",
                "Any added noise.",
                "Not a proxy: it cannot be computed on a real recording without a reference.",
                "The clean reference."),
)}


class QualityConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    window_s: float = Field(default=10.0, ge=0.5, le=600)
    step_s: float = Field(default=5.0, gt=0, le=600)
    mains_hz: float = Field(default=60.0, gt=0, le=1000)


@dataclass
class QualityWindow:
    start_s: float
    end_s: float
    features: dict[str, float | None]
    #: The window equals its reference up to a constant, so its SNR is infinite, not unknown.
    noise_free: bool = False


def _runs_at_least(mask_equal: np.ndarray, minimum: int) -> np.ndarray:
    """Mark samples in runs of equal values. ``mask_equal[i]`` means ``x[i] == x[i+1]``."""
    n = mask_equal.size + 1
    marked = np.zeros(n, dtype=bool)
    edges = np.diff(np.concatenate(([0], mask_equal.astype(np.int8), [0])))
    for start, stop in zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True):
        if stop - start + 1 >= minimum:
            marked[start : stop + 1] = True
    return marked


def _baseline(x: FloatArray, fs: float) -> FloatArray | None:
    """Component below 0.5 Hz, or ``None`` when it cannot be isolated.

    The segment may be too short, or the sampling frequency too low to hold anything else.
    """
    if fs / 2 <= BASELINE_HZ:
        return None
    sos = sps.butter(2, BASELINE_HZ, btype="lowpass", fs=fs, output="sos")
    settle = settling_samples(sos)
    if x.size <= settle:
        return None
    return sps.sosfiltfilt(sos, x, padtype="odd", padlen=settle)


def _running_level(x: FloatArray, fs: float) -> FloatArray:
    """Running medians that remove the waves of a beat and keep steps."""
    for seconds in STEP_MEDIANS_S:
        x = ndimage.median_filter(x, size=2 * round(seconds * fs / 2) + 1, mode="nearest")
    return x


def quality_windows(
    x: FloatArray, fs: float, config: QualityConfig, reference: FloatArray | None = None,
    missing: np.ndarray | None = None,
) -> list[QualityWindow]:
    """Compute every feature over sliding windows. Incomplete final windows are not used.

    ``missing`` marks the samples that the recording lacks and that were filled in ``x``.
    """
    signal, fs = as_signal(x), check_sampling_frequency(fs)
    width, step = round(config.window_s * fs), max(1, round(config.step_s * fs))
    if width > signal.size:
        raise InvalidParameterError(
            f"The {config.window_s:g} s window is longer than the {signal.size / fs:g} s segment."
        )
    bounds = [(start, start + width) for start in range(0, signal.size - width + 1, step)]
    return measure_windows(signal, fs, bounds, config.mains_hz, reference, missing)


def measure_windows(
    signal: FloatArray, fs: float, bounds: Sequence[tuple[int, int]], mains_hz: float,
    reference: FloatArray | None = None, missing: np.ndarray | None = None,
) -> list[QualityWindow]:
    """Compute every feature in the given half-open sample ranges.

    Some features compare a window with the whole ``signal``, so they need all of it.
    """
    shortest = min(stop - start for start, stop in bounds)
    if shortest < 2:
        raise InvalidParameterError(
            f"At {fs:g} Hz a window holds fewer than two samples, so nothing can be measured in "
            "it. Use a longer window."
        )
    difference = np.diff(signal)
    equal = difference == 0
    flat = _runs_at_least(equal, max(2, round(0.1 * fs)))
    extreme = (signal == signal.max()) | (signal == signal.min())
    clipped = _runs_at_least(equal, 3) & extreme
    baseline = _baseline(signal, fs)
    level = _running_level(signal, fs)
    span = max(1, round(STEP_SPAN_S * fs))
    usual_slope = _usual_steepest(np.abs(difference), max(2, round(fs)))
    windows: list[QualityWindow] = []
    for start, stop in bounds:
        part = slice(start, stop)
        features = _window_features(signal[part], fs, mains_hz)
        features["missing_fraction"] = None if missing is None else float(np.mean(missing[part]))
        features["flat_fraction"] = float(np.mean(flat[part]))
        features["clipped_fraction"] = float(np.mean(clipped[part]))
        steepest = float(np.max(np.abs(difference[start : stop - 1])))
        features["slope_ratio"] = steepest / usual_slope if usual_slope > 0 else None
        features["baseline_sd"] = features["baseline_ratio"] = features["step_ratio"] = None
        if baseline is not None:
            features["baseline_sd"] = float(np.std(baseline[part]))
            rest = float(np.std(signal[part] - baseline[part]))
            if rest > 0:
                features["baseline_ratio"] = features["baseline_sd"] / rest
                change = np.abs(level[part][span:] - level[part][:-span])
                features["step_ratio"] = float(np.max(change, initial=0.0)) / rest
        features["snr_db"] = None
        noise_free = False
        if reference is not None:
            power = float(np.var(reference[part]))
            error = signal[part] - reference[part]
            error = error - error.mean()
            noise_free = is_rounding_error(error, signal[part], reference[part])
            if power > 0 and not noise_free:
                features["snr_db"] = 10 * math.log10(power / float(np.mean(error**2)))
        windows.append(QualityWindow(start / fs, stop / fs,
                                     {name: features[name] for name in FEATURES}, noise_free))
    return windows


def _usual_steepest(slope: FloatArray, block: int) -> float:
    """Median over blocks of the steepest change in each block."""
    count = max(1, slope.size // block)
    if slope.size < block:
        return float(np.max(slope, initial=0.0))
    return float(np.median(slope[: count * block].reshape(count, block).max(axis=1)))


def _window_features(x: FloatArray, fs: float, mains: float) -> dict[str, float | None]:
    duration = x.size / fs
    sd = float(np.std(x))
    varies = not is_constant(x)  # The shape of a distribution of rounding errors means nothing.
    features: dict[str, float | None] = {
        "sd": sd,
        "peak_to_peak": float(np.ptp(x)),
        "noise_sigma": mad_sigma(pywt.dwt(x, "db4")[1]),
        "kurtosis": float(stats.kurtosis(x, fisher=False)) if varies else None,
        "skewness": float(stats.skew(x)) if varies else None,
    }
    # One Hann-windowed periodogram: windows are short, so averaging would cost resolution.
    f, p = sps.periodogram(x, fs, window="hann", detrend="constant")

    def power(low: float, high: float) -> float:
        return float(np.sum(p[(f >= low) & (f < high)]))

    def ratio(name: str, top: float, bottom: float) -> float | None:
        if duration < FEATURES[name].minimum_window_s or bottom <= 0:
            return None
        return top / bottom

    everything = power(0.5, math.inf)
    low = ratio("baseline_power_ratio", power(0, 1), power(0, 40))
    features["baseline_power_ratio"] = None if low is None else 1.0 - low
    features["qrs_power_ratio"] = ratio("qrs_power_ratio", power(5, 15), power(5, 40))
    wide_enough = fs / 2 > BROADBAND_HZ + 5
    features["high_frequency_ratio"] = (
        ratio("high_frequency_ratio", power(BROADBAND_HZ, math.inf), everything)
        if wide_enough else None
    )
    order = np.maximum(np.round(f / mains), 1.0)
    outside = np.abs(f - order * mains) > MAINS_HALF_WIDTH_HZ
    features["broadband_ratio"] = (
        ratio("broadband_ratio", float(np.sum(p[outside & (f >= BROADBAND_HZ)])),
              float(np.sum(p[outside & (f >= 0.5)])))
        if wide_enough else None
    )
    features["mains_ratio"] = features["mains_excess_db"] = None
    if mains + MAINS_HALF_WIDTH_HZ < fs / 2:
        features["mains_ratio"] = ratio(
            "mains_ratio", power(mains - MAINS_HALF_WIDTH_HZ, mains + MAINS_HALF_WIDTH_HZ),
            everything)
        distance = np.abs(f - mains)
        line = p[distance <= MAINS_HALF_WIDTH_HZ]
        around = p[(distance > MAINS_HALF_WIDTH_HZ) & (distance <= MAINS_NEIGHBOUR_HZ)]
        if (duration >= FEATURES["mains_excess_db"].minimum_window_s and around.size
                and np.mean(around) > 0 and np.mean(line) > 0):
            features["mains_excess_db"] = 10 * math.log10(float(np.mean(line) / np.mean(around)))
    return features


class QualityRule(BaseModel):
    """A researcher-defined criterion. A window matching it is flagged."""

    model_config = ConfigDict(extra="forbid")

    feature: str
    operator: Literal["below", "above"]
    threshold: float = Field(allow_inf_nan=False)


def flag_windows(windows: list[QualityWindow], rules: list[QualityRule]) -> list[bool | None]:
    """Whether each window meets at least one rule.

    ``None`` means undecidable: no rule fired and at least one needed an unavailable feature.
    """
    for rule in rules:
        if rule.feature not in FEATURES:
            raise InvalidParameterError(f"Unknown quality feature '{rule.feature}'.")
    flags: list[bool | None] = []
    for window in windows:
        fired, undecidable = False, False
        for rule in rules:
            value = window.features[rule.feature]
            if value is None:
                undecidable = True
            elif (value < rule.threshold) if rule.operator == "below" else (
                value > rule.threshold
            ):
                fired = True
        flags.append(True if fired else (None if undecidable else False))
    return flags
