"""Windowed signal-quality indicators.

These are *proxies*. Except for the SNR, which needs a clean reference, none of them measures
error. No thresholds are built in, because no universal threshold exists: suitable values depend
on the lead, the electrodes, the sampling frequency and the purpose.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
import pywt
from pydantic import BaseModel, ConfigDict, Field
from scipy import signal as sps
from scipy import stats

from ..core import (
    FloatArray,
    InvalidParameterError,
    as_signal,
    check_sampling_frequency,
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
    limitation: str
    minimum_window_s: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


FEATURES: dict[str, FeatureSpec] = {spec.id: spec for spec in (
    FeatureSpec("sd", "Standard deviation", "signal", r"\operatorname{sd}(x)",
                "Overall variability in the window.",
                "Rises with noise and with genuine ECG amplitude alike."),
    FeatureSpec("peak_to_peak", "Peak-to-peak amplitude", "signal", r"\max x - \min x",
                "Full amplitude range.", "Set by the single largest excursion."),
    FeatureSpec("flat_fraction", "Flat fraction", "",
                r"\tfrac1N\,\#\{n \in \text{constant runs} \ge 100\,\text{ms}\}",
                "Share of samples in stretches that do not change for at least 100 ms: lead-off "
                "or a disconnected input.",
                "Noise on a disconnected lead hides the flat line."),
    FeatureSpec("clipped_fraction", "Clipped fraction", "",
                r"\tfrac1N\,\#\{n \in \text{runs} \ge 3 \text{ at the segment extremes}\}",
                "Share of samples held at the largest or smallest value of the whole segment: "
                "amplifier saturation.",
                "Filtering or resampling before import removes the exact repetition it needs."),
    FeatureSpec("baseline_sd", "Baseline SD", "signal",
                r"\operatorname{sd}\bigl((h_{LP,\,0.5\,\mathrm{Hz}} * x)\bigr)",
                "Variation of the component below 0.5 Hz, extracted from the whole segment.",
                "Slow heart rates contribute a little power near 0.5 Hz."),
    FeatureSpec("baseline_power_ratio", "Relative power above baseline (basSQI)", "",
                r"1 - \frac{P(0\text{–}1\,\mathrm{Hz})}{P(0\text{–}40\,\mathrm{Hz})}",
                "Near 1 when little power lies below 1 Hz.",
                "The mean is removed first, so a constant offset does not count.", 4.0),
    FeatureSpec("qrs_power_ratio", "QRS band power ratio (pSQI)", "",
                r"\frac{P(5\text{–}15\,\mathrm{Hz})}{P(5\text{–}40\,\mathrm{Hz})}",
                "Concentration of power where QRS energy is expected.",
                "Motion artifacts in the same band raise it. Wide beats change it as well.", 2.0),
    FeatureSpec("high_frequency_ratio", "Power above 40 Hz", "",
                r"\frac{P(40\,\mathrm{Hz}\text{–}f_s/2)}{P(0.5\,\mathrm{Hz}\text{–}f_s/2)}",
                "Share of power above the main ECG band, mostly muscle and mains.",
                "Depends on the sampling frequency and on filtering in the recorder.", 2.0),
    FeatureSpec("mains_ratio", "Mains power ratio", "",
                r"\frac{P(f_0 \pm 1\,\mathrm{Hz})}{P(0.5\,\mathrm{Hz}\text{–}f_s/2)}",
                "Share of power within 1 Hz of the mains frequency.",
                "The mains frequency must be stated correctly.", 2.0),
    FeatureSpec("noise_sigma", "Wavelet noise estimate", "signal",
                r"\operatorname{median}|d_1| / 0.6745",
                "Robust estimate of the white-noise SD from the finest wavelet level (db4).",
                "Covers only the top octave below Nyquist, and assumes white noise. Baseline "
                "wander is invisible to it."),
    FeatureSpec("kurtosis", "Kurtosis (kSQI)", "",
                r"\operatorname{E}[(x-\mu)^4]/\sigma^4",
                "Peakedness of the amplitude distribution. Gaussian noise gives 3; a clean ECG "
                "is much higher.",
                "Isolated spikes raise it too. Falls with increasing heart rate."),
    FeatureSpec("skewness", "Skewness (sSQI)", "", r"\operatorname{E}[(x-\mu)^3]/\sigma^3",
                "Asymmetry of the amplitude distribution.",
                "The sign depends on the lead, so only the change is informative."),
    FeatureSpec("snr_db", "True SNR", "dB",
                r"10\log_{10}\frac{\operatorname{var}(s)}{\operatorname{var}(x - s)}",
                "Actual SNR of the window. Available only with a clean reference.",
                "Not a proxy: it cannot be computed on a real recording without a reference."),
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
    """Component below 0.5 Hz, or ``None`` when the segment is too short to isolate it."""
    sos = sps.butter(2, 0.5, btype="lowpass", fs=fs, output="sos")
    settle = settling_samples(sos)
    if x.size <= settle:
        return None
    return sps.sosfiltfilt(sos, x, padtype="odd", padlen=settle)


def quality_windows(
    x: FloatArray, fs: float, config: QualityConfig, reference: FloatArray | None = None
) -> list[QualityWindow]:
    """Compute every feature over sliding windows. Incomplete final windows are not used."""
    signal, fs = as_signal(x), check_sampling_frequency(fs)
    width, step = round(config.window_s * fs), max(1, round(config.step_s * fs))
    if width > signal.size:
        raise InvalidParameterError(
            f"The {config.window_s:g} s window is longer than the {signal.size / fs:g} s segment."
        )
    equal = np.diff(signal) == 0
    flat = _runs_at_least(equal, max(2, round(0.1 * fs)))
    extreme = (signal == signal.max()) | (signal == signal.min())
    clipped = _runs_at_least(equal, 3) & extreme
    baseline = _baseline(signal, fs)
    windows: list[QualityWindow] = []
    for start in range(0, signal.size - width + 1, step):
        part = slice(start, start + width)
        features = _window_features(signal[part], fs, config)
        features["flat_fraction"] = float(np.mean(flat[part]))
        features["clipped_fraction"] = float(np.mean(clipped[part]))
        features["baseline_sd"] = None if baseline is None else float(np.std(baseline[part]))
        features["snr_db"] = None
        noise_free = False
        if reference is not None:
            power = float(np.var(reference[part]))
            error = signal[part] - reference[part]
            error = error - error.mean()
            noise_free = is_rounding_error(error, signal[part], reference[part])
            if power > 0 and not noise_free:
                features["snr_db"] = 10 * math.log10(power / float(np.mean(error**2)))
        windows.append(QualityWindow(start / fs, (start + width) / fs,
                                     {name: features[name] for name in FEATURES}, noise_free))
    return windows


def _window_features(x: FloatArray, fs: float, config: QualityConfig) -> dict[str, float | None]:
    duration = x.size / fs
    sd = float(np.std(x))
    features: dict[str, float | None] = {
        "sd": sd,
        "peak_to_peak": float(np.ptp(x)),
        "noise_sigma": mad_sigma(pywt.dwt(x, "db4")[1]),
        "kurtosis": float(stats.kurtosis(x, fisher=False)) if sd > 0 else None,
        "skewness": float(stats.skew(x)) if sd > 0 else None,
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
    features["high_frequency_ratio"] = (
        ratio("high_frequency_ratio", power(40, math.inf), everything) if fs / 2 > 45 else None
    )
    mains = config.mains_hz
    features["mains_ratio"] = (
        ratio("mains_ratio", power(mains - 1, mains + 1), everything)
        if mains + 1 < fs / 2 else None
    )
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
