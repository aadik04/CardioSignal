"""Audit of the results by independent calculation.

Every expected value here comes from a definition written out with plain NumPy or the standard
library, not from SciPy's signal functions and not from CardioSignal. A mistake in the choice or
use of a library function would therefore show up as a difference.
"""

import itertools
import math

import numpy as np
import pytest
import pywt

from research_engine.core import (
    ALGORITHMS,
    DataImportError,
    InvalidParameterError,
    NumericalInstabilityError,
)
from research_engine.data import load_csv
from research_engine.evaluation import EvaluationConfig, detect_qrs, evaluate
from research_engine.evaluation.spectral import mean_coherence, power_spectral_density
from research_engine.evaluation.statistics import Observation, compare_to_baseline, summarise
from research_engine.experiments import build_condition
from research_engine.experiments.config import RecordingSelection
from research_engine.noise_models import NoiseConfig
from research_engine.quality_assessment.features import QualityConfig, quality_windows

FS = 360.0

# Filters


def analogue_prototype(family, order, ripple_db=0.1, attenuation_db=40.0):
    """Zeros, poles and gain of the normalised analogue low-pass from the textbook formulas."""
    angle = np.pi * (2 * np.arange(1, order + 1) - 1) / (2 * order)
    if family == "butterworth":
        return np.array([]), -np.sin(angle) + 1j * np.cos(angle), 1.0
    if family == "chebyshev1":
        epsilon = math.sqrt(10 ** (ripple_db / 10) - 1)
        a = math.asinh(1 / epsilon) / order
        poles = -math.sinh(a) * np.sin(angle) + 1j * math.cosh(a) * np.cos(angle)
        gain = np.prod(-poles).real
        return np.array([]), poles, gain / (math.sqrt(1 + epsilon**2) if order % 2 == 0 else 1)
    a = math.asinh(math.sqrt(10 ** (attenuation_db / 10) - 1)) / order
    poles = 1 / (-math.sinh(a) * np.sin(angle) + 1j * math.cosh(a) * np.cos(angle))
    zeros = np.array([1j / np.cos(value) for value in angle if abs(np.cos(value)) > 1e-12])
    return zeros, poles, (np.prod(-poles) / np.prod(-zeros)).real


def bilinear_response(family, band, order, low, high, frequencies):
    """Response of the digital filter: band transformation and frequency warping by hand."""
    def warp(f):
        return 2 * FS * np.tan(np.pi * f / FS)

    s = 1j * warp(frequencies)
    if band == "lowpass":
        s = s / warp(high)
    elif band == "highpass":
        s = warp(low) / s
    else:
        s = (s**2 + warp(low) * warp(high)) / ((warp(high) - warp(low)) * s)
        s = 1 / s if band == "bandstop" else s
    zeros, poles, gain = analogue_prototype(family, order)
    numerator = np.prod(s[:, None] - zeros, axis=1) if zeros.size else 1.0
    return gain * numerator / np.prod(s[:, None] - poles, axis=1)


@pytest.mark.parametrize("order", [1, 2, 3, 4, 8])
@pytest.mark.parametrize("band", ["lowpass", "highpass", "bandpass", "bandstop"])
@pytest.mark.parametrize("family", ["butterworth", "chebyshev1", "chebyshev2"])
def test_filter_families_follow_their_analogue_prototypes(family, band, order):
    frequencies = np.array([0.05, 0.3, 0.5, 1, 5, 15, 30, 40, 45, 60, 100, 170])
    settings = {"band": band, "low_hz": 0.5, "high_hz": 40.0, "order": order, "mode": "causal"}
    stated = ALGORITHMS.get(family).frequency_response(settings, FS, frequencies)
    expected = bilinear_response(family, band, order, 0.5, 40.0, frequencies)
    np.testing.assert_allclose(stated, expected, atol=1e-8)


def test_causal_filter_is_its_difference_equation(rng):
    x = rng.standard_normal(1500)
    k = math.tan(math.pi * 40 / FS)
    scale = 1 / (1 + math.sqrt(2) * k + k * k)
    b = (k * k * scale, 2 * k * k * scale, k * k * scale)
    a = (2 * (k * k - 1) * scale, (1 - math.sqrt(2) * k + k * k) * scale)
    # The state starts as if the first sample had always been present.
    x1 = x2 = y1 = y2 = x[0]
    expected = np.empty(x.size)
    for n, value in enumerate(x):
        y = b[0] * value + b[1] * x1 + b[2] * x2 - a[0] * y1 - a[1] * y2
        x1, x2, y1, y2 = value, x1, y, y1
        expected[n] = y
    result = ALGORITHMS.get("butterworth").process(
        x, FS, {"band": "lowpass", "high_hz": 40.0, "order": 2, "mode": "causal"})
    np.testing.assert_allclose(result.output, expected, atol=1e-12)


def test_wavelet_denoising_with_an_own_transform(rng):
    """Plain loops over the filter bank instead of PyWavelets' transform."""
    low, high, back_low, back_high = map(np.array, pywt.Wavelet("sym8").filter_bank)
    taps = low.size

    def split(x):
        order = np.arange(-(taps - 1), x.size + taps) % (2 * x.size)
        extended = np.concatenate((x, x[::-1]))[order]
        rows = [extended[2 * i + taps - np.arange(taps)] for i in range((x.size + taps - 1) // 2)]
        return np.array([row @ low for row in rows]), np.array([row @ high for row in rows])

    def join(smooth, detail, size):
        up = np.zeros((2, 2 * smooth.size))
        up[0, ::2], up[1, ::2] = smooth, detail
        return (np.convolve(up[0], back_low) + np.convolve(up[1], back_high))[taps - 2:][:size]

    x = 0.05 * np.cumsum(rng.standard_normal(700)) + 0.1 * rng.standard_normal(700)
    smooth, details, sizes = x, [], []
    for _ in range(4):
        sizes.append(smooth.size)
        smooth, detail = split(smooth)
        details.append(detail)
    sigma = np.median(np.abs(details[0])) / 0.6744897501960817
    threshold = sigma * math.sqrt(2 * math.log(x.size))
    for detail, size in zip(details[::-1], sizes[::-1], strict=True):
        shrunk = np.sign(detail) * np.maximum(np.abs(detail) - threshold, 0)
        smooth = join(smooth, shrunk, size)
    result = ALGORITHMS.get("wavelet").process(x, FS, {"wavelet": "sym8", "level": 4})
    np.testing.assert_allclose(result.output, smooth, atol=1e-10)


# Noise, spectra and metrics


def by_definition(clean, noisy, output, beats):
    """Metrics for an exclusion of 1 s at each end and removed means."""
    edge = round(FS)
    s, x, y = (part[edge:-edge] - part[edge:-edge].mean() for part in (clean, noisy, output))
    raw = clean[edge:-edge]
    error, power = s - y, float(np.mean(s**2))
    inside = np.zeros(s.size, bool)
    for beat in beats - edge:
        inside[max(0, beat - 18): max(0, beat + 19)] = True
    return {
        "snr_db": 10 * math.log10(power / np.mean(error**2)),
        "snr_improvement_db": 10 * math.log10(np.mean((s - x) ** 2) / np.mean(error**2)),
        "rmse": math.sqrt(np.mean(error**2)),
        "mae": np.mean(np.abs(error)),
        "pearson_r": np.sum(s * y) / math.sqrt(np.sum(s**2) * np.sum(y**2)),
        "prd_percent": 100 * math.sqrt(np.sum(error**2) / np.sum(raw**2)),
        "prdn_percent": 100 * math.sqrt(np.mean(error**2) / power),
        "qrs_rmse": math.sqrt(np.mean(error[inside] ** 2)),
        "non_qrs_rmse": math.sqrt(np.mean(error[~inside] ** 2)),
    }


@pytest.mark.parametrize("target", [-6, 0, 12])
@pytest.mark.parametrize("method", ["identity", "butterworth", "wavelet", "quality_aware"])
def test_from_added_noise_to_metrics(ecg, method, target):
    noise = NoiseConfig(label="mix", target_snr_db=target, components=[
        {"type": "emg", "weight": 1}, {"type": "powerline", "weight": 2}])
    condition = build_condition(RecordingSelection(recording_id="x"), noise, 3, lambda _: ecg)
    clean, noisy = ecg.channel(0), condition.signal
    assert np.array_equal(clean + condition.noise.noise, noisy)
    added = noisy - clean
    assert 10 * math.log10(np.var(clean) / np.var(added)) == pytest.approx(target, abs=1e-9)
    first, second = condition.noise.components
    assert np.var(second) / np.var(first) == pytest.approx(2)
    output = ALGORITHMS.get(method).process(noisy, FS, {}).output
    beats = ecg.beat_samples()
    report = evaluate(output, FS, reference=clean, reference_kind="synthetic_clean",
                      beats=beats, unprocessed=noisy, config=EvaluationConfig())
    for name, value in by_definition(clean, noisy, output, beats).items():
        assert report.values[name] == pytest.approx(value, rel=1e-9, abs=1e-9), name


def test_welch_density_by_definition(rng):
    x = rng.standard_normal(7200) + 3
    size, hop = 1440, 720
    window = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(size) / size)
    parts = [x[i: i + size] for i in range(0, x.size - size + 1, hop)]
    power = np.mean([np.abs(np.fft.rfft(window * (p - p.mean()))) ** 2 for p in parts], axis=0)
    power /= FS * np.sum(window**2)
    power[1:-1] *= 2
    np.testing.assert_allclose(power_spectral_density(x, FS).values, power, atol=1e-14)


# Adaptive filters


def test_rls_solves_the_weighted_least_squares_problem_at_every_sample(rng):
    u = rng.standard_normal(250)
    d = np.convolve(u, [0.5, -0.3])[:250] + 0.2 * rng.standard_normal(250)
    size, forgetting, loading = 4, 0.98, 0.01
    rows = np.array([[u[n - k] if n >= k else 0.0 for k in range(size)] for n in range(250)])
    expected = np.empty(250)
    for n in range(250):
        weight = forgetting ** np.arange(n - 1, -1, -1.0)
        matrix = (rows[:n].T * weight) @ rows[:n] + loading * forgetting**n * np.eye(size)
        expected[n] = d[n] - rows[n] @ np.linalg.solve(matrix, (rows[:n].T * weight) @ d[:n])
    result = ALGORITHMS.get("rls").process(
        d, FS, {"length": size, "forgetting": forgetting, "regularisation": loading}, u)
    np.testing.assert_allclose(result.output, expected, atol=1e-9)


@pytest.mark.parametrize("method", ["butterworth", "elliptic", "bessel", "notch", "fir"])
def test_a_causal_method_does_not_see_the_future(method, rng):
    x = rng.standard_normal(4000)
    changed = x.copy()
    changed[2000:] += 5
    outputs = [ALGORITHMS.get(method).process(part, FS, {"mode": "causal"}).output[:2000]
               for part in (x, changed)]
    np.testing.assert_allclose(*outputs, atol=1e-13)


# Statistics


def test_paired_tests_by_definition(rng):
    values = rng.normal(0.4, 1, 9)
    observations = [Observation(i, 1, "base", 0.0) for i in range(9)]
    observations += [Observation(i, 1, "new", float(v)) for i, v in enumerate(values)]
    result = compare_to_baseline(observations, "base")[0]
    ranks = np.argsort(np.argsort(np.abs(values))) + 1
    smaller = min(ranks[values > 0].sum(), ranks[values < 0].sum())
    sums = [np.dot(signs, np.arange(1, 10)) for signs in itertools.product((0, 1), repeat=9)]
    assert result.wilcoxon_p == pytest.approx(
        np.mean([total <= smaller or total >= 45 - smaller for total in sums]))
    # Student's t density with 8 degrees of freedom, integrated numerically.
    t = values.mean() / (values.std(ddof=1) / 3)
    grid = np.linspace(0, abs(t), 100_001)
    density = (math.gamma(4.5) / (math.sqrt(8 * math.pi) * math.gamma(4))
               * (1 + grid**2 / 8) ** -4.5)
    area = (density.sum() - (density[0] + density[-1]) / 2) * grid[1]
    assert result.t_test_p == pytest.approx(1 - 2 * area, abs=1e-8)
    assert summarise(list(values)).mean == pytest.approx(values.mean())


# Defects found by random settings and damaged input


@pytest.mark.parametrize("mode", ["causal", "zero_phase"])
@pytest.mark.parametrize(("method", "settings"), [
    ("butterworth", {"band": "highpass", "low_hz": 1e-9}),
    ("chebyshev1", {"band": "lowpass", "high_hz": 1e-9}),
    ("notch", {"frequency_hz": 1e-8, "n_harmonics": 1}),
])
def test_a_cutoff_that_rounds_to_zero_is_refused(method, settings, mode):
    with pytest.raises(NumericalInstabilityError):
        ALGORITHMS.get(method).process(np.arange(500.0), FS, settings | {"mode": mode})


def test_a_random_walk_that_never_settles_is_refused():
    clean = np.sin(np.arange(2000) / 10)
    noise = NoiseConfig(label="x", target_snr_db=6, components=[
        {"type": "baseline_wander", "parameters": {"shape": "random_walk", "high_hz": 1e-12}}])
    recording = load_csv(csv(*clean), name="x", fs=FS)
    with pytest.raises(InvalidParameterError, match="too close to 0 Hz"):
        build_condition(RecordingSelection(recording_id="x"), noise, 1, lambda _: recording)


def test_a_band_stop_filter_that_amplifies_is_reported_or_refused(rng):
    x = rng.standard_normal(3600)
    fir = ALGORITHMS.get("fir")
    settings = {"band": "bandstop", "high_hz": 40.0, "order": 300}
    reported = fir.process(x, FS, settings | {"low_hz": 0.5})
    assert any("amplifies" in text for text in reported.warnings)
    with pytest.raises(NumericalInstabilityError, match="amplifies"):
        fir.process(x, FS, settings | {"low_hz": 0.01})
    for usual in ({}, {"band": "bandstop", "low_hz": 58.0, "high_hz": 62.0, "order": 1000},
                  {"band": "highpass"}, {"band": "lowpass", "window": "kaiser"}):
        assert not any("amplifies" in text for text in fir.process(x, FS, usual).warnings)


def test_a_temporarily_unstable_adaptive_filter_is_reported(rng):
    ecg, reference = rng.standard_normal((2, 3600))
    # A single weight divided by the present reference value alone: huge when that is near zero.
    wild = ALGORITHMS.get("nlms").process(ecg, FS, {"length": 1, "step_size": 1.0}, reference)
    assert np.max(np.abs(wild.output)) > 100 * np.max(np.abs(ecg))
    assert any("temporarily unstable" in text for text in wild.warnings)
    calm = ALGORITHMS.get("nlms").process(ecg, FS, {}, reference)
    assert not any("unstable" in text for text in calm.warnings)


def test_beat_detection_needs_enough_bandwidth(rng):
    x = rng.standard_normal(1200)
    with pytest.raises(InvalidParameterError, match="above 40 Hz"):
        detect_qrs(x, 40.0)
    report = evaluate(x, 40.0, reference=None, reference_kind="none",
                      beats=np.array([200, 400, 600]), config=EvaluationConfig())
    assert report.values["qrs_f1"] is None
    assert "above 40 Hz" in report.unavailable["qrs_f1"]


def test_flat_parts_cause_no_numerical_warnings():
    """RuntimeWarning counts as an error here."""
    impulse = np.zeros(1200)
    impulse[-1] = 1
    detect_qrs(impulse, 60.0)
    assert mean_coherence(np.zeros(3600), np.ones(3600), FS, 0.5, 40) is None
    x = 1e6 + 1e-10 * np.random.default_rng(1).standard_normal(3600)
    window = quality_windows(x, FS, QualityConfig())[0]
    assert window.features["kurtosis"] is None
    assert window.features["skewness"] is None


def csv(*rows, header="ecg"):
    return "\n".join([header, *map(str, rows)]).encode()


def test_impossible_amplitudes_are_refused():
    with pytest.raises(DataImportError, match="cannot be amplitudes"):
        load_csv(csv(*range(100), 1e308), name="x", fs=250)


def test_doubtful_files_carry_a_remark():
    assert "unusually high" in load_csv(csv(*range(100)), name="x", fs=1e6).warnings[0]
    repeated = load_csv(csv(*(f"{i},{i % 7}" for i in range(100)), header="I,I"), name="x", fs=250)
    assert "same name" in repeated.warnings[0]


def test_wrong_text_encoding_is_explained():
    with pytest.raises(DataImportError, match="UTF-8"):
        load_csv("I (µV)\n1\n2\n".encode("latin-1"), name="x", fs=250)
