import numpy as np
import pytest
from scipy import signal as sps

from research_engine.core import ALGORITHMS, InvalidParameterError, InvalidSignalError
from research_engine.filtering.common import largest_pole_radius

FS = 360.0
N = 7200
T = np.arange(N) / FS
# Exactly 6 s, so every whole-hertz probe completes a whole number of cycles.
MIDDLE = slice(2520, 4680)


def run(name, x, fs=FS, **params):
    return ALGORITHMS.get(name).process(x, fs, params)


def gain_at(name, frequency, **params):
    """Measured steady-state amplitude and phase of a unit sinusoid through the filter."""
    y = run(name, np.sin(2 * np.pi * frequency * T), **params).output[MIDDLE]
    basis = np.exp(-2j * np.pi * frequency * T[MIDDLE])
    return 2j * np.mean(y * basis)  # complex gain relative to sin


LTI = [
    ("identity", {}),
    ("butterworth", {"band": "lowpass", "high_hz": 40}),
    ("butterworth", {"band": "highpass", "low_hz": 5}),
    ("butterworth", {"band": "bandpass", "low_hz": 3, "high_hz": 40}),
    ("butterworth", {"band": "bandstop", "low_hz": 40, "high_hz": 80}),
    ("iir", {"design": "cheby1", "band": "lowpass", "high_hz": 40}),
    ("iir", {"design": "cheby2", "band": "lowpass", "high_hz": 60}),
    ("iir", {"design": "elliptic", "band": "bandpass", "low_hz": 4, "high_hz": 40}),
    ("iir", {"design": "bessel", "band": "lowpass", "high_hz": 40}),
    ("notch", {"frequency_hz": 60, "quality": 10}),
    ("notch", {"frequency_hz": 50, "quality": 10, "n_harmonics": 3}),
]
FIR = [
    ("fir", {"band": band, "low_hz": 10, "high_hz": 40, "order": 200, "window": window})
    for band in ("lowpass", "highpass", "bandpass", "bandstop")
    for window in ("hamming", "kaiser")
]
CASES = [(n, p | ({"mode": m} if n != "identity" else {})) for n, p in LTI
         for m in ("causal", "zero_phase")]
CASES += [(n, p | {"mode": m}) for n, p in FIR
          for m in ("causal", "zero_phase", "delay_compensated")]


@pytest.mark.parametrize(("name", "params"), CASES)
def test_published_response_matches_actual_behaviour(name, params):
    """The plotted frequency response must describe what the filter really does, incl. phase."""
    frequencies = np.array([2.0, 12.0, 25.0, 55.0, 90.0])
    predicted = ALGORITHMS.get(name).frequency_response(params, FS, frequencies)
    measured = np.array([gain_at(name, f, **params) for f in frequencies])
    assert np.abs(measured - predicted).max() < 2e-3


@pytest.mark.parametrize("order", [1, 2, 4, 8])
def test_butterworth_cutoff_is_minus_3_db_once_and_minus_6_db_twice(order):
    common = {"band": "lowpass", "high_hz": 30.0, "order": order}
    assert abs(gain_at("butterworth", 30.0, mode="causal", **common)) == pytest.approx(
        1 / np.sqrt(2), rel=1e-3)
    assert abs(gain_at("butterworth", 30.0, mode="zero_phase", **common)) == pytest.approx(
        0.5, rel=1e-3)


def test_butterworth_matches_the_analytic_magnitude():
    order, cutoff = 4, 30.0
    frequencies = np.array([10.0, 30.0, 60.0, 90.0])
    h = ALGORITHMS.get("butterworth").frequency_response(
        {"band": "lowpass", "high_hz": cutoff, "order": order, "mode": "causal"}, FS, frequencies)
    warped = np.tan(np.pi * frequencies / FS) / np.tan(np.pi * cutoff / FS)
    assert np.abs(h) == pytest.approx(1 / np.sqrt(1 + warped ** (2 * order)))


def test_notch_removes_its_frequency_and_keeps_neighbours():
    assert abs(gain_at("notch", 60.0, frequency_hz=60, quality=10)) < 1e-6
    assert abs(gain_at("notch", 20.0, frequency_hz=60, quality=10)) == pytest.approx(1, abs=5e-3)
    edge = 60 * (np.sqrt(1 + 1 / 400) + 1 / 20)  # analogue -3 dB edge for Q = 10
    assert abs(gain_at("notch", edge, frequency_hz=60, quality=10, mode="causal")) == (
        pytest.approx(1 / np.sqrt(2), abs=0.02))


@pytest.mark.parametrize("mode", ["zero_phase", "causal"])
def test_iir_output_equals_direct_scipy_call(rng, mode):
    x = rng.standard_normal(4000)
    y = run("butterworth", x, low_hz=5, high_hz=40, order=3, mode=mode).output
    sos = sps.butter(3, [5, 40], btype="bandpass", fs=FS, output="sos")
    reference = sps.sosfiltfilt(sos, x) if mode == "zero_phase" else sps.sosfilt(sos, x)
    # Boundary handling differs by design, so only the settled interior must agree.
    assert y[1000:3000] == pytest.approx(reference[1000:3000], abs=1e-9)


class TestFir:
    def test_causal_delay_is_half_the_order(self):
        x = np.sin(2 * np.pi * 5 * T)
        result = run("fir", x, band="lowpass", high_hz=40, order=100, mode="causal")
        assert result.delay_samples == 50
        assert result.output[MIDDLE] == pytest.approx(x[2470:4630], abs=5e-3)

    def test_delay_compensation_is_the_shifted_causal_output(self, rng):
        x = rng.standard_normal(3000)
        params = {"band": "bandpass", "low_hz": 5, "high_hz": 40, "order": 120}
        causal = run("fir", x, mode="causal", **params).output
        compensated = run("fir", x, mode="delay_compensated", **params).output
        assert compensated[200:2800] == pytest.approx(causal[260:2860], abs=1e-12)

    def test_impulse_response_is_the_design(self):
        x = np.zeros(1000)
        x[300] = 1.0
        y = run("fir", x, band="lowpass", high_hz=40, order=60, mode="causal").output
        assert y[300:361] == pytest.approx(sps.firwin(61, 40, fs=FS), abs=1e-14)

    def test_odd_order_is_refused(self):
        with pytest.raises(InvalidParameterError, match="even"):
            run("fir", T, order=101)

    def test_unresolvable_transition_is_reported(self):
        result = run("fir", T, band="highpass", low_hz=0.5, order=100)
        assert any("transition band" in text for text in result.warnings)

    def test_longer_than_the_signal(self):
        x = np.sin(2 * np.pi * 5 * T[:400])
        for mode in ("causal", "delay_compensated", "zero_phase"):
            result = run("fir", x, order=1000, mode=mode)
            assert result.output.size == 400
            assert any("longer than the segment" in text for text in result.warnings)


class TestBoundaries:
    @pytest.mark.parametrize("mode", ["zero_phase", "causal"])
    def test_constant_offset_produces_no_step_response(self, mode):
        x = np.full(5000, 3.0)
        low = run("butterworth", x, band="lowpass", high_hz=40, mode=mode).output
        high = run("butterworth", x, band="highpass", low_hz=0.5, mode=mode).output
        assert low == pytest.approx(x, abs=1e-6)
        assert high == pytest.approx(np.zeros(5000), abs=1e-6)

    def test_padding_covers_the_settling_time(self):
        result = run("butterworth", np.zeros(20000), band="highpass", low_hz=0.5)
        assert result.diagnostics["padding_s"] >= result.diagnostics["settling_time_s"]

    def test_settling_time_predicts_the_decay(self):
        x = np.zeros(20000)
        x[0:2] = [0.0, 1.0]
        result = run("butterworth", x, band="lowpass", high_hz=2, order=2, mode="causal")
        assert np.abs(result.output[2 * result.transient_samples:]).max() < (
            1e-3 * np.abs(result.output).max())

    def test_short_segment_is_reported(self):
        result = run("butterworth", np.sin(T[:360]), band="highpass", low_hz=0.5)
        assert any("settle" in text for text in result.warnings)


class TestValidation:
    @pytest.mark.parametrize(("name", "params"), [
        ("butterworth", {"high_hz": 180}),
        ("butterworth", {"high_hz": 200}),
        ("butterworth", {"low_hz": 0}),
        ("butterworth", {"low_hz": 50, "high_hz": 40}),
        ("butterworth", {"order": 0}),
        ("butterworth", {"order": 2.5}),
        ("butterworth", {"order": True}),
        ("butterworth", {"band": "allpass"}),
        ("butterworth", {"cutoff": 10}),
        ("butterworth", {"high_hz": float("nan")}),
        ("butterworth", {"high_hz": "40"}),
        ("butterworth", {"high_hz": None}),
        ("notch", {"frequency_hz": 180}),
        ("notch", {"frequency_hz": 60, "n_harmonics": 3}),
        ("iir", {"design": "elliptic", "passband_ripple_db": 0}),
    ])
    def test_invalid_parameters(self, name, params):
        with pytest.raises(InvalidParameterError):
            run(name, T, **params)

    def test_unused_cutoff_is_not_checked(self):
        run("butterworth", T, band="lowpass", low_hz=500, high_hz=40)

    def test_limits_follow_the_sampling_frequency(self):
        run("butterworth", T, fs=360.0, band="lowpass", high_hz=150)
        with pytest.raises(InvalidParameterError, match="Nyquist"):
            run("butterworth", T, fs=250.0, band="lowpass", high_hz=150)

    @pytest.mark.parametrize("bad", [[np.nan] * 100, np.ones(5), np.ones((50, 2))])
    def test_invalid_signals(self, bad):
        with pytest.raises(InvalidSignalError):
            run("butterworth", bad)

    @pytest.mark.parametrize("order", range(1, 13))
    def test_every_allowed_order_is_stable(self, order):
        algorithm = ALGORITHMS.get("butterworth")
        for low, high in ((0.05, 40.0), (0.5, 100.0)):
            params = algorithm.resolve({"low_hz": low, "high_hz": high, "order": order})
            assert largest_pole_radius(algorithm.design(params, FS)) < 1


CAUSAL = [("butterworth", {"mode": "causal"}), ("iir", {"mode": "causal"}),
          ("notch", {"mode": "causal"}), ("fir", {"mode": "causal"})]
OFFLINE = [("butterworth", {}), ("fir", {}), ("fir", {"mode": "zero_phase"}), ("wavelet", {})]


@pytest.mark.parametrize(("name", "params"), CAUSAL + OFFLINE)
def test_declared_causality_is_true(rng, name, params):
    """Change only the future and see whether the past output moves."""
    x = rng.standard_normal(3600)
    changed = x.copy()
    changed[1800:] += rng.standard_normal(1800)
    first, second = run(name, x, **params), run(name, changed, **params)
    past_moved = np.max(np.abs(first.output[:1800] - second.output[:1800])) > 1e-9
    assert past_moved == (first.processing_class != "causal")


@pytest.mark.parametrize("name", [a.id for a in ALGORITHMS.all() if not a.requires_reference])
def test_input_is_never_modified(rng, name):
    x = rng.standard_normal(3600)
    before = x.copy()
    run(name, x)
    assert np.array_equal(x, before)
