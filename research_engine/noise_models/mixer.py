r"""Combination of noise components at a controlled level.

**Power definition of SNR** (default), consistent with the evaluation metrics:

.. math:: SNR = 10 \log_{10} \frac{\operatorname{var}(s)}{\operatorname{var}(n)}

Variance is used rather than mean square because a constant electrode offset carries no
waveform information, yet would dominate the "signal power" of many real recordings.

**QRS-amplitude definition**, after the WFDB ``nst`` program used to build NSTDB:
:math:`S = \bar{A}_{pp}^2 / 8`, where :math:`\bar{A}_{pp}` is the trimmed mean peak-to-peak
amplitude of the normal QRS complexes, and :math:`\sqrt N` is the trimmed mean of the RMS noise
in one-second blocks. Ventricular beats are left out because their size differs. The two
definitions give different numbers for the same mixture.

:func:`generate_noise` returns the noise alone. :func:`inject_noise` adds it and returns the clean
signal, the noise and the noisy signal together, with the SNR measured again on the result.
"""

from __future__ import annotations

import contextlib
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..core import (
    FloatArray,
    IntArray,
    InvalidParameterError,
    InvalidSignalError,
    NumericalInstabilityError,
    as_signal,
    check_sampling_frequency,
    is_constant,
)
from .config import NoiseConfig
from .models import RecordingResolver, get_noise_model


@dataclass
class NoiseRealisation:
    """A generated noise waveform and a full account of how it was produced."""

    noise: FloatArray
    components: list[FloatArray]
    details: list[dict[str, Any]]
    active: np.ndarray
    achieved: dict[str, float | None] = field(default_factory=dict)


def power_snr_db(clean: FloatArray, noise: FloatArray) -> float:
    """``10 log10(var(clean) / var(noise))``. Infinite when the noise is constant."""
    if is_constant(clean):
        raise InvalidSignalError(
            "The clean signal is constant, so it has no power and its SNR is undefined. Set the "
            "noise level by amplitude instead."
        )
    if is_constant(noise):
        return math.inf
    return 10.0 * math.log10(float(np.var(clean)) / float(np.var(noise)))


def _trimmed_mean(values: np.ndarray) -> float:
    """Mean after discarding the largest and smallest 5 %, as in WFDB ``sigamp``."""
    ordered = np.sort(values)
    cut = int(0.05 * ordered.size)
    return float(np.mean(ordered[cut : ordered.size - cut]))


def qrs_signal_power(clean: FloatArray, fs: float, beats: IntArray | None) -> float:
    """QRS-based signal power, trimmed-mean peak-to-peak amplitude squared over 8.

    ``beats`` are the normal beats (:data:`NORMAL_BEAT_SYMBOLS`). Windows extend 50 ms on either
    side of each annotation; the first 300 beats are used.
    """
    if beats is None or beats.size == 0:
        raise InvalidParameterError(
            "The QRS-amplitude SNR definition needs beat annotations of normal beats, which this "
            "segment lacks. "
            "Use the power definition instead."
        )
    half = round(0.05 * fs)
    inside = beats[(beats >= half) & (beats + half < clean.size)][:300]
    if inside.size == 0:
        raise InvalidParameterError("No complete QRS window lies inside the segment.")
    amplitudes = np.array([np.ptp(clean[b - half : b + half + 1]) for b in inside])
    return _trimmed_mean(amplitudes) ** 2 / 8.0


def blockwise_noise_power(noise: FloatArray, fs: float) -> float:
    """Square of the trimmed-mean RMS over one-second blocks (first 300 s)."""
    size = max(2, round(fs))
    count = min(300, noise.size // size)
    if count == 0:
        return float(np.var(noise))
    blocks = noise[: count * size].reshape(count, size)
    return _trimmed_mean(np.std(blocks, axis=1)) ** 2


def snr_db(
    clean: FloatArray, noise: FloatArray, fs: float, definition: str, beats: IntArray | None
) -> float:
    """SNR in dB under the named definition."""
    if definition == "power":
        return power_snr_db(clean, noise)
    signal_power = qrs_signal_power(clean, fs, beats)
    noise_power = blockwise_noise_power(noise, fs)
    if noise_power == 0:
        return math.inf
    return 10.0 * math.log10(signal_power / noise_power)


def component_rng(seed: int, index: int) -> np.random.Generator:
    """Independent stream for one component.

    Streams are derived with ``SeedSequence`` spawn keys, so adding or removing a later
    component does not change the realisation of the earlier ones.
    """
    return np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(index,)))


def generate_noise(
    clean: FloatArray,
    fs: float,
    config: NoiseConfig,
    seed: int,
    *,
    beats: IntArray | None = None,
    resolver: RecordingResolver | None = None,
) -> NoiseRealisation:
    """Realise ``config`` for ``clean``. The clean signal is read, never modified.

    ``beats`` are the normal beats of the segment, needed for the QRS-amplitude definition.
    """
    clean = as_signal(clean, name="clean signal")
    fs = check_sampling_frequency(fs)
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**32:
        raise InvalidParameterError("The random seed must be an integer from 0 to 2^32 - 1.")
    n = clean.size
    components: list[FloatArray] = []
    details: list[dict[str, Any]] = []
    active = np.zeros(n, dtype=bool)
    for index, item in enumerate(config.components):
        model = get_noise_model(item.type)
        params = model.resolve(item.parameters)
        i0 = round(item.onset_s * fs)
        i1 = n if item.duration_s is None else min(n, i0 + round(item.duration_s * fs))
        if i0 + 2 <= n and i1 - i0 < 2:
            raise InvalidParameterError(
                f"{model.name} lasts {item.duration_s:g} s, which is less than two samples at "
                f"{fs:g} Hz."
            )
        if i1 - i0 < 2:
            raise InvalidParameterError(
                f"{model.name} starts at {item.onset_s:g} s, outside the {n / fs:g} s segment."
            )
        raw, effective = model.generate(i1 - i0, fs, params, component_rng(seed, index), resolver)
        raw = raw - raw.mean()
        rms = float(np.sqrt(np.mean(raw**2)))
        if not math.isfinite(rms) or rms <= 1e-300:
            raise InvalidParameterError(f"{model.name} is constant here and cannot be scaled.")
        level = math.sqrt(item.weight) if config.level_mode == "snr" else item.rms_amplitude
        waveform = np.zeros(n)
        waveform[i0:i1] = raw * (level / rms)
        active[i0:i1] = True
        components.append(waveform)
        details.append({
            "type": model.id,
            "name": model.name,
            "version": model.version,
            "parameters": params | effective,
            "onset_s": i0 / fs,
            "end_s": i1 / fs,
        })
    noise = np.sum(components, axis=0)
    region = active if config.snr_scope == "active" else np.ones(n, dtype=bool)
    region_beats = _beats_in_region(beats, region)
    if config.level_mode == "snr":
        assert config.target_snr_db is not None
        current = snr_db(clean[region], noise[region], fs, config.snr_definition, region_beats)
        if not math.isfinite(current):
            raise InvalidParameterError("The combined noise cancels out and cannot be scaled.")
        gain = 10.0 ** ((current - config.target_snr_db) / 20.0)
        noise *= gain
        components = [component * gain for component in components]
    for detail, component in zip(details, components, strict=True):
        window = component[round(detail["onset_s"] * fs) : round(detail["end_s"] * fs)]
        detail |= _level(window)
    return NoiseRealisation(noise, components, details, active,
                            _achieved(clean, noise, fs, active, beats))


def _level(noise: FloatArray) -> dict[str, float]:
    return {"rms_amplitude": float(np.sqrt(np.mean(noise**2))),
            "peak_amplitude": float(np.max(np.abs(noise)))}


def _achieved(
    clean: FloatArray, noise: FloatArray, fs: float, active: np.ndarray, beats: IntArray | None
) -> dict[str, float | None]:
    """The SNR under every definition that applies. ``None`` where one does not."""
    achieved: dict[str, float | None] = {
        "power_snr_db": None, "power_snr_active_db": None, "qrs_amplitude_snr_db": None}
    # A flat signal has no power, and a segment may lack a complete QRS window.
    with contextlib.suppress(InvalidSignalError):
        achieved["power_snr_db"] = power_snr_db(clean, noise)
    if active.sum() >= 2:
        with contextlib.suppress(InvalidSignalError):
            achieved["power_snr_active_db"] = power_snr_db(clean[active], noise[active])
    if beats is not None and beats.size:
        with contextlib.suppress(InvalidParameterError):
            achieved["qrs_amplitude_snr_db"] = snr_db(clean, noise, fs, "qrs_amplitude", beats)
    return achieved


#: Largest accepted difference between requested and measured SNR, in dB. The usual difference is
#: about 1e-13; more than this means that the noise is lost in the rounding of the signal.
SNR_TOLERANCE_DB = 1e-3


@dataclass(frozen=True)
class Mixture:
    """Clean signal, injected noise and noisy signal, kept apart. The arrays are read-only.

    ``noisy`` is the floating-point sum ``clean + noise``, so the two parts reproduce it exactly.
    ``check`` compares the requested SNR with the one measured on ``noisy - clean``, which is all
    that an observer of the two signals could compute. It is ``None`` if amplitudes were set.
    """

    clean: FloatArray
    noise: FloatArray
    noisy: FloatArray
    realisation: NoiseRealisation
    check: dict[str, Any] | None


def inject_noise(
    clean: FloatArray,
    fs: float,
    config: NoiseConfig,
    seed: int,
    *,
    beats: IntArray | None = None,
    resolver: RecordingResolver | None = None,
) -> Mixture:
    """Add noise at a controlled level and verify the level on the result."""
    clean = as_signal(clean, name="clean signal")
    realisation = generate_noise(clean, fs, config, seed, beats=beats, resolver=resolver)
    noisy = clean + realisation.noise
    check = None
    if config.level_mode == "snr":
        assert config.target_snr_db is not None
        observed = noisy - clean
        everywhere = np.ones(clean.size, dtype=bool)
        region = realisation.active if config.snr_scope == "active" else everywhere
        measured = snr_db(clean[region], observed[region], fs, config.snr_definition,
                          _beats_in_region(beats, region))
        deviation = measured - config.target_snr_db
        if not abs(deviation) <= SNR_TOLERANCE_DB:
            raise NumericalInstabilityError(
                f"The noise is too small to be represented next to this signal: {measured:.4g} dB "
                f"were reached instead of {config.target_snr_db:g} dB."
            )
        check = {"definition": config.snr_definition, "scope": config.snr_scope,
                 "target_db": config.target_snr_db, "measured_db": measured,
                 "deviation_db": deviation}
    noise = realisation.noise
    for array in (clean, noise, noisy, *realisation.components):
        array.setflags(write=False)
    return Mixture(clean, noise, noisy, realisation, check)


def describe_stored_noise(
    clean: FloatArray, noise: FloatArray, fs: float, beats: IntArray | None,
    components: list[FloatArray] | None = None, details: list[dict[str, Any]] | None = None,
    start_s: float = 0.0,
) -> NoiseRealisation:
    """Describe the noise that is stored with a recording and measure its SNR again.

    ``details`` describe the ``components`` as they were generated. Their times and levels are
    adapted to the segment, which begins at ``start_s``. Without them the noise is one component.
    """
    active = noise != 0
    duration = noise.size / fs
    if components and details and len(components) == len(details):
        parts = components
        described = [
            detail | {"onset_s": min(duration, max(0.0, detail["onset_s"] - start_s)),
                      "end_s": min(duration, max(0.0, detail["end_s"] - start_s))} | _level(part)
            for detail, part in zip(details, components, strict=True)
        ]
    else:
        parts = [noise]
        described = [{"type": "stored", "name": "Noise stored with the recording", "version": "",
                      "parameters": {}, "onset_s": 0.0, "end_s": duration, **_level(noise)}]
    return NoiseRealisation(noise, parts, described, active,
                            _achieved(clean, noise, fs, active, beats))


def _beats_in_region(beats: IntArray | None, region: np.ndarray) -> IntArray | None:
    """Map beat samples to indices of ``signal[region]``, dropping those outside."""
    if beats is None:
        return None
    position = np.cumsum(region) - 1
    return position[beats[region[beats]]].astype(np.int64)
