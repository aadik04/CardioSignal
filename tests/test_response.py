"""The response analysis that the Filtering Laboratory shows."""

import numpy as np
import pytest

from research_engine.core import ALGORITHMS
from research_engine.filtering import analyse_response

FS = 360.0


def analyse(*steps, fs=FS):
    result = analyse_response([(ALGORITHMS.get(name), params) for name, params in steps], fs)
    assert result is not None
    return result


def phase_at(result, f):
    return float(np.interp(f, result.frequencies, result.phase_deg))


@pytest.mark.parametrize("order", [100, 600, 4000, 20000])
def test_linear_phase_of_long_filters(order):
    """phi = -360 f (order / 2) / fs, over many turns that a plain unwrapping would lose."""
    result = analyse(("fir", {"mode": "causal", "band": "lowpass", "order": order}))
    f = result.frequencies
    passband = (f > 0.1) & (f < 35)
    assert result.phase_deg[passband] == pytest.approx(-360 * f[passband] * order / 2 / FS,
                                                       rel=1e-9, abs=1e-6)
    assert result.group_delay_ms == pytest.approx(np.full(f.size, 1e3 * order / 2 / FS))


@pytest.mark.parametrize("order", [1, 2, 3, 4, 6, 8])
def test_butterworth_phase_at_the_cutoff(order):
    """45 degrees per order at the cutoff: lagging for low-pass, leading for high-pass."""
    low = analyse(("butterworth", {"mode": "causal", "band": "lowpass", "order": order}))
    high = analyse(("butterworth", {"mode": "causal", "band": "highpass", "order": order}))
    assert phase_at(low, 40.0) == pytest.approx(-45 * order, abs=0.01)
    assert phase_at(high, 0.5) == pytest.approx(45 * order, abs=0.01)


@pytest.mark.parametrize("name", ["butterworth", "chebyshev1", "chebyshev2", "elliptic", "bessel",
                                  "notch"])
def test_group_delay_is_the_slope_of_the_phase(name):
    algorithm = ALGORITHMS.get(name)
    f = np.linspace(1, 35, 200)
    step = 1e-4
    before, after = (np.angle(algorithm.frequency_response({"mode": "causal"}, FS, f + d))
                     for d in (-step, step))
    change = np.angle(np.exp(1j * (after - before)))
    expected = -change / (2 * np.pi * 2 * step / FS)
    assert algorithm.group_delay({"mode": "causal"}, FS, f) == pytest.approx(expected, abs=1e-4)


def test_zero_phase_has_no_phase_and_no_delay():
    result = analyse(("butterworth", {}), ("notch", {}))
    known = np.isfinite(result.phase_deg)
    assert np.all(result.phase_deg[known] == 0)
    assert np.all(result.group_delay_ms[np.isfinite(result.group_delay_ms)] == 0)
    assert result.qrs_delay_ms == 0


def test_steps_multiply_and_delays_add():
    a, b = ("butterworth", {"mode": "causal"}), ("fir", {"mode": "causal", "order": 100})
    f = np.linspace(0.5, 170, 300)
    product = np.prod([ALGORITHMS.get(n).frequency_response(p, FS, f) for n, p in (a, b)], axis=0)
    both = analyse(a, b)
    at = np.interp(f, both.frequencies, np.abs(both.response))
    assert at == pytest.approx(np.abs(product), abs=2e-3)
    assert both.qrs_delay_ms == pytest.approx(analyse(a).qrs_delay_ms + 1e3 * 50 / FS)


def test_measured_edges():
    once = analyse(("butterworth", {"mode": "causal", "order": 3}))
    assert once.half_power_hz == pytest.approx([0.5, 40.0], abs=1e-6)
    # Two passes move the -3 dB points inwards, to where one pass loses 1.5 dB.
    twice = analyse(("butterworth", {"band": "lowpass", "order": 3}))
    x = (np.sqrt(2) - 1) ** (1 / 6)
    edge = FS / np.pi * np.arctan(x * np.tan(np.pi * 40 / FS))
    assert twice.half_power_hz == pytest.approx([edge], abs=1e-6)


@pytest.mark.parametrize("quality", [5.0, 30.0, 500.0])
def test_grid_shows_the_true_depth_and_edges_of_narrow_notches(quality):
    result = analyse(("notch", {"mode": "causal", "quality": quality}))
    assert result.magnitude_db.min() < -200
    assert result.frequencies[np.argmin(result.magnitude_db)] == 60.0
    low, high = result.half_power_hz
    assert high - low == pytest.approx(60 / quality, rel=0.02)


def test_very_low_cutoff_is_resolved():
    result = analyse(("butterworth", {"band": "highpass", "low_hz": 0.05, "order": 2}))
    assert result.magnitude_db.min() < -40
    assert len(result.half_power_hz) == 1


def test_signal_dependent_methods_have_no_response():
    steps = [(ALGORITHMS.get("butterworth"), {}), (ALGORITHMS.get("wavelet"), {})]
    assert analyse_response(steps, FS) is None


def test_facts_name_what_the_cutoff_means():
    [cheby2] = analyse(("chebyshev2", {"band": "lowpass"})).designs
    [mark] = cheby2.facts.marks
    assert (mark.frequency_hz, mark.kind, mark.level_db) == (60.0, "cutoff", -80.0)
    assert "stopband" in mark.meaning
    assert cheby2.facts.passes == 2
    [notch] = analyse(("notch", {"n_harmonics": 2})).designs
    assert [item.frequency_hz for item in notch.facts.marks] == [60.0, 120.0]


def test_every_stated_level_is_true():
    """Gain at each marked cutoff, from the response, against the statement next to the chart."""
    for name in ("butterworth", "chebyshev1", "chebyshev2", "elliptic", "bessel", "fir"):
        for mode in ("causal", "zero_phase"):
            steps = (name, {"mode": mode, "band": "lowpass"})
            [design] = analyse(steps).designs
            for mark in design.facts.marks:
                h = ALGORITHMS.get(name).frequency_response(steps[1], FS,
                                                            np.array([mark.frequency_hz]))
                assert 20 * np.log10(abs(h[0])) == pytest.approx(mark.level_db, abs=0.01), name
