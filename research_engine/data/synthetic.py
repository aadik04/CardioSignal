r"""Synthetic ECG with an exactly known clean waveform and exactly known beat times.

Each beat ``k`` is a sum of five Gaussian waves placed relative to its R peak time
:math:`r_k`:

.. math::
    s(t) = \sum_k \sum_{w \in \{P,Q,R,S,T\}} a_w
           \exp\!\left(-\frac{(t - r_k - \delta_{w,k})^2}{2\sigma_{w,k}^2}\right)

The P, Q, R and S timings do not depend on the rate. The T offset and width scale with
:math:`\sqrt{RR_k}` (Bazett-type rate adaptation), where :math:`RR_k` is the preceding interval.

The choice of Gaussian waves follows the morphology model of McSharry et al. (2003).
This is *not* their coupled differential-equation model: the waveform is evaluated in
closed form so the clean reference has no integration error.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np

from ..core import (
    Annotations,
    FloatArray,
    InvalidParameterError,
    ParameterSpec,
    Recording,
    check_sampling_frequency,
    resolve_parameters,
)

#: 1.1.0: configurable wave shapes; the T wave of the beat before the recording is included.
GENERATOR_VERSION = "1.1.0"


@dataclass(frozen=True)
class Wave:
    """One Gaussian component: amplitude (mV), offset from R (s) and width (s)."""

    amplitude_mv: float
    offset_s: float
    sigma_s: float
    rate_adaptive: bool = False


#: Default morphology. Amplitudes and durations are typical of a normal adult lead II.
#: They are plausible teaching values, not estimates from a population.
MORPHOLOGY: dict[str, Wave] = {
    "P": Wave(0.12, -0.170, 0.022),
    "Q": Wave(-0.10, -0.028, 0.008),
    "R": Wave(1.10, 0.0, 0.010),
    "S": Wave(-0.25, 0.030, 0.009),
    "T": Wave(0.30, 0.270, 0.045, rate_adaptive=True),
}

_SHAPE = "Waveform shape"


def _amplitude(label: str, minimum: float = -5.0) -> ParameterSpec:
    wave = MORPHOLOGY[label]
    return ParameterSpec(f"{label.lower()}_amplitude_mv", f"{label} amplitude", "float",
                         wave.amplitude_mv, f"Peak of the {label} wave before scaling. "
                         "Negative values invert it." if minimum < 0 else
                         f"Peak of the {label} wave before scaling.", "mV",
                         minimum=minimum, maximum=5.0, group=_SHAPE)


PARAMETERS: tuple[ParameterSpec, ...] = (
    ParameterSpec("duration_s", "Duration", "float", 30.0, "Length of the recording.", "s",
                  minimum=2.0, maximum=3600.0),
    ParameterSpec("fs", "Sampling frequency", "float", 360.0,
                  "Sampling frequency. 360 Hz matches the MIT-BIH databases. At least 150 Hz is "
                  "required so that the QRS complex is not aliased.", "Hz",
                  minimum=150.0, maximum=5000.0),
    ParameterSpec("heart_rate_bpm", "Mean heart rate", "float", 70.0, "Mean heart rate.", "bpm",
                  minimum=30.0, maximum=180.0),
    ParameterSpec("rr_std_ms", "RR variability (SD)", "float", 25.0,
                  "Standard deviation of independent Gaussian beat-to-beat variation.", "ms",
                  minimum=0.0, maximum=200.0),
    ParameterSpec("rsa_amplitude_ms", "Respiratory modulation", "float", 20.0,
                  "Peak amplitude of sinusoidal RR modulation at the respiratory rate.", "ms",
                  minimum=0.0, maximum=200.0),
    ParameterSpec("respiratory_rate_hz", "Respiratory rate", "float", 0.25,
                  "Frequency of the respiratory modulation.", "Hz", minimum=0.05, maximum=0.6),
    ParameterSpec("amplitude_scale", "Amplitude scale", "float", 1.0,
                  "Factor applied to every wave.", "", minimum=0.05, maximum=10.0),
    ParameterSpec("p_wave", "Include P waves", "bool", True, "Include the P wave."),
    ParameterSpec("seed", "Random seed", "int", 1, "Seed of the RR interval generator.", "",
                  minimum=0, maximum=2**32 - 1),
    _amplitude("P"), _amplitude("Q"), _amplitude("R", minimum=0.05), _amplitude("S"),
    _amplitude("T"),
    ParameterSpec("p_offset_ms", "P peak before R peak", "float", 170.0,
                  "Time from the P peak to the R peak.", "ms", minimum=60.0, maximum=500.0,
                  group=_SHAPE),
    ParameterSpec("p_width_ms", "P width (SD)", "float", 22.0,
                  "Standard deviation of the Gaussian. The visible width is about four times it.",
                  "ms", minimum=5.0, maximum=80.0, group=_SHAPE),
    ParameterSpec("qrs_width_factor", "QRS width factor", "float", 1.0,
                  "Stretches the Q, R and S waves and their spacing. Above about 1.5 the complex "
                  "is wider than normal.", "", minimum=0.3, maximum=3.0, group=_SHAPE),
    ParameterSpec("t_offset_ms", "T peak after R peak", "float", 270.0,
                  "At an RR interval of 1 s. It scales with the square root of RR.", "ms",
                  minimum=100.0, maximum=600.0, group=_SHAPE),
    ParameterSpec("t_width_ms", "T width (SD)", "float", 45.0,
                  "Standard deviation of the Gaussian at an RR interval of 1 s.", "ms",
                  minimum=10.0, maximum=150.0, group=_SHAPE),
)

_MINIMUM_RR_S = 0.3
#: A Gaussian of SD sigma has the spectrum exp(-2 (pi sigma f)^2). It has fallen to 1/1000 at the
#: Nyquist frequency if sigma * fs reaches this value, so aliasing is negligible.
_MINIMUM_SIGMA_SAMPLES = math.sqrt(2.0 * math.log(1000.0)) / math.pi


def morphology(params: Mapping[str, Any]) -> dict[str, Wave]:
    """The waves described by resolved parameters, in the order P, Q, R, S, T."""
    factor = params["qrs_width_factor"]
    waves: dict[str, Wave] = {}
    for label, default in MORPHOLOGY.items():
        amplitude = params[f"{label.lower()}_amplitude_mv"]
        if label == "P":
            offset, sigma = -params["p_offset_ms"] / 1000, params["p_width_ms"] / 1000
        elif label == "T":
            offset, sigma = params["t_offset_ms"] / 1000, params["t_width_ms"] / 1000
        else:
            offset, sigma = default.offset_s * factor, default.sigma_s * factor
        if amplitude != 0 and (label != "P" or params["p_wave"]):
            waves[label] = Wave(amplitude, offset, sigma, default.rate_adaptive)
    return waves


def _check_shape(waves: Mapping[str, Wave], fs: float, mean_rr: float) -> tuple[str, ...]:
    """Refuse shapes that are aliased or out of order. Returns remarks on permitted ones.

    A wave is taken to extend two standard deviations to either side of its peak.
    """
    narrowest = min(wave.sigma_s for wave in waves.values())
    if narrowest * fs < _MINIMUM_SIGMA_SAMPLES:
        raise InvalidParameterError(
            f"The narrowest wave (SD {1000 * narrowest:.3g} ms) would be aliased at {fs:g} Hz. "
            f"Use at least {math.ceil(_MINIMUM_SIGMA_SAMPLES / narrowest)} Hz or wider waves."
        )
    extent = {}
    for label, wave in waves.items():
        scale = math.sqrt(mean_rr) if wave.rate_adaptive else 1.0
        extent[label] = (scale * (wave.offset_s - 2 * wave.sigma_s),
                         scale * (wave.offset_s + 2 * wave.sigma_s))
    qrs = [extent[label] for label in "QRS" if label in extent]
    start, end = min(item[0] for item in qrs), max(item[1] for item in qrs)
    if "P" in extent and extent["P"][1] > start:
        raise InvalidParameterError("The P wave would overlap the QRS complex. Move it earlier, "
                                    "make it narrower or reduce the QRS width.")
    if "T" in extent and extent["T"][0] < end:
        raise InvalidParameterError("The T wave would overlap the QRS complex. Move it later, "
                                    "make it narrower or reduce the QRS width.")
    following, name = (extent["P"][0], "P wave") if "P" in extent else (start, "QRS complex")
    if "T" in extent and extent["T"][1] > mean_rr + following:
        return (f"At {60 / mean_rr:g} bpm the T wave overlaps the next {name}, so the two are not "
                "visible separately. The model does not shorten the PR interval with the rate.",)
    return ()


def beat_times(params: Mapping[str, Any], margin_s: float = 0.0) -> FloatArray:
    """R peak times in seconds, covering the recording and at least ``margin_s`` on either side.

    Beats earlier than half an interval before the recording follow at the mean interval, without
    a random part. The random sequence of the others therefore does not depend on the margin.
    """
    mean_rr = 60.0 / params["heart_rate_bpm"]
    rng = np.random.default_rng(params["seed"])
    times = [-0.5 * mean_rr]
    end = params["duration_s"] + max(2.0 * mean_rr, margin_s)
    while times[-1] < end:
        phase = 2.0 * math.pi * params["respiratory_rate_hz"] * times[-1]
        interval = (
            mean_rr
            + 1e-3 * params["rsa_amplitude_ms"] * math.sin(phase)
            + 1e-3 * params["rr_std_ms"] * float(rng.standard_normal())
        )
        times.append(times[-1] + max(interval, _MINIMUM_RR_S))
    earlier = np.arange(math.ceil(margin_s / mean_rr), 0, -1)
    return np.concatenate([times[0] - mean_rr * earlier, times])


def generate_ecg(params: Mapping[str, Any] | None = None, *, name: str | None = None) -> Recording:
    """Generate a noise-free synthetic ECG with one ``N`` annotation per R peak."""
    p = resolve_parameters(PARAMETERS, params)
    fs = check_sampling_frequency(p["fs"])
    n = round(p["duration_s"] * fs)
    t = np.arange(n) / fs
    mean_rr = 60.0 / p["heart_rate_bpm"]
    waves = morphology(p)
    remarks = _check_shape(waves, fs, mean_rr)
    # Waves of beats outside the recording can reach into it. Beyond 8 sigma nothing is left.
    reach = max(abs(wave.offset_s) + 8 * wave.sigma_s for wave in waves.values())
    r_times = beat_times(p, reach * max(1.0, math.sqrt(mean_rr)))
    signal = np.zeros(n)
    for k in range(r_times.size):
        # The interval before the first beat is not simulated; the mean stands in for it.
        rr = r_times[k] - r_times[k - 1] if k else mean_rr
        adaptation = math.sqrt(rr)
        for wave in waves.values():
            factor = adaptation if wave.rate_adaptive else 1.0
            centre = r_times[k] + wave.offset_s * factor
            sigma = wave.sigma_s * factor
            # Beyond 8 sigma a Gaussian is below 1.3e-14 of its peak.
            lo = max(0, math.ceil((centre - 8 * sigma) * fs))
            hi = min(n, math.floor((centre + 8 * sigma) * fs) + 1)
            if lo < hi:
                z = (t[lo:hi] - centre) / sigma
                signal[lo:hi] += wave.amplitude_mv * p["amplitude_scale"] * np.exp(-0.5 * z * z)
    samples = np.rint(r_times * fs).astype(np.int64)
    samples = samples[(samples >= 0) & (samples < n)]
    return Recording(
        name=name or f"Synthetic ECG, {p['heart_rate_bpm']:g} bpm",
        signals=signal[:, np.newaxis],
        fs=fs,
        channel_names=("ECG",),
        units=("mV",),
        origin="synthetic",
        source_format="synthetic",
        annotations=Annotations(samples, ("N",) * samples.size, "the generator, exact R times"),
        metadata={
            "generator": "gaussian_sum_ecg",
            "generator_version": GENERATOR_VERSION,
            "parameters": p,
            "notice": "Synthetic demonstration data. Not recorded from a person.",
        },
        provenance=({"operation": "generate_synthetic_ecg", "version": GENERATOR_VERSION,
                     "parameters": p},),
        start_time_s=0.0,
        warnings=remarks,
    )
