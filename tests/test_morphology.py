"""Shape measurements on beats built from Gaussian waves whose changes are known exactly."""

import math

import numpy as np
import pytest

from research_engine.core import ALGORITHMS
from research_engine.data import generate_ecg
from research_engine.evaluation import EvaluationConfig, average_beat, evaluate
from research_engine.evaluation.morphology import compare_average_beats

FS = 1000.0
RR = 0.9
BEATS = np.arange(1, 31) * int(RR * FS)
N = BEATS[-1] + 900

BASE = {"p": (0.15, -0.170, 0.020), "r": (1.0, 0.0, 0.010), "t": (0.30, 0.260, 0.045)}


def build(offset=0.0, polarity=1.0, **changes):
    """ECG with waves (amplitude, centre from the R peak in s, sigma in s), some replaced."""
    x = np.full(N, offset)
    t = np.arange(N) / FS
    for amplitude, centre, sigma in (BASE | changes).values():
        for beat in BEATS / FS:
            x += polarity * amplitude * np.exp(-((t - beat - centre) ** 2) / (2 * sigma**2))
    return x


def compare(test, reference=None, lag=0, beats=BEATS, fs=FS):
    result = compare_average_beats(build() if reference is None else reference, test, fs, beats,
                                   lag)
    assert not isinstance(result, str), result
    return result


def test_no_change():
    result = compare(build())
    assert not result.unavailable
    assert all(value == 0 for value in result.values.values())


def test_single_waves_are_measured_separately():
    result = compare(build(t=(0.24, 0.260, 0.045), p=(0.18, -0.170, 0.020))).values
    assert result["t_amplitude_change_percent"] == pytest.approx(-20, abs=0.3)
    assert result["p_amplitude_change_percent"] == pytest.approx(20, abs=0.3)
    assert result["r_shift_ms"] == pytest.approx(0, abs=0.01)
    assert result["qrs_width_change_ms"] == pytest.approx(0, abs=0.05)
    assert result["t_shift_ms"] == pytest.approx(0, abs=0.1)


def test_intervals():
    result = compare(build(t=(0.30, 0.272, 0.045), p=(0.15, -0.185, 0.020))).values
    assert result["t_shift_ms"] == pytest.approx(12, abs=0.2)
    assert result["p_shift_ms"] == pytest.approx(-15, abs=0.2)


def test_r_amplitude_counts_from_the_isoelectric_level():
    result = compare(np.roll(build(r=(0.85, 0.0, 0.010), offset=2.0), 300), lag=300).values
    assert result["r_amplitude_change_percent"] == pytest.approx(-15, abs=0.1)


def test_qrs_width_is_the_full_width_at_half_maximum():
    result = compare(build(r=(1.0, 0.0, 0.014))).values
    assert result["qrs_width_change_ms"] == pytest.approx(
        2 * math.sqrt(2 * math.log(2)) * 4, abs=0.05)


def test_st_level_counts_from_the_isoelectric_level():
    plateau = build()
    for beat in BEATS:
        plateau[beat + 60 : beat + 120] += 0.08
    result = compare(plateau + 5.0).values
    assert result["st_level_change"] == pytest.approx(0.08, abs=1e-9)
    assert compare(build(offset=-3.0)).values["st_level_change"] == pytest.approx(0, abs=1e-12)


@pytest.mark.parametrize("delay", [-40, 25, 300])
def test_a_pure_delay_shifts_only_the_r_peak(delay):
    result = compare(np.roll(build(), delay), lag=delay).values
    assert result.pop("r_shift_ms") == pytest.approx(delay, abs=1e-6)
    assert all(value == pytest.approx(0, abs=1e-6) for value in result.values())


def test_inverted_lead_gives_the_same_changes():
    upright = compare(build(t=(0.24, 0.265, 0.045))).values
    inverted = compare(build(t=(0.24, 0.265, 0.045), polarity=-1),
                       reference=build(polarity=-1)).values
    # Relative changes and times agree. The ST level is a voltage and changes its sign.
    upright["st_level_change"] *= -1
    assert inverted == pytest.approx(upright, abs=1e-9)


def test_inaccurate_annotations_do_not_matter(rng):
    jittered = BEATS + rng.integers(-15, 16, BEATS.size)
    exact, rough = compare(build(t=(0.2, 0.26, 0.045))), None
    rough = compare(build(t=(0.2, 0.26, 0.045)), beats=jittered)
    assert rough.values == pytest.approx(exact.values, abs=1e-9)


def test_noise_averages_out(rng):
    noisy = build() + 0.05 * rng.standard_normal(N)
    result = compare(noisy).values
    assert abs(result["t_amplitude_change_percent"]) < 8
    assert abs(result["st_level_change"]) < 0.02
    beat = average_beat(noisy, FS, BEATS)
    expected = 1.2533 * 0.05 / math.sqrt(beat.beats)
    assert np.median(beat.standard_error) == pytest.approx(expected, rel=0.15)


class TestRefusals:
    def test_absent_wave(self):
        flat = build(p=(0.0, -0.17, 0.02))
        result = compare(build(), reference=flat)
        assert "no distinct P wave" in result.unavailable["p_amplitude_change_percent"]
        assert "t_amplitude_change_percent" in result.values

    def test_vanished_wave_has_an_amplitude_but_no_position(self):
        result = compare(build(t=(0.03, 0.26, 0.045)))
        assert result.values["t_amplitude_change_percent"] == pytest.approx(-90, abs=0.5)
        assert "t_shift_ms" in result.unavailable

    def test_too_noisy_output(self, rng):
        result = compare(build() + 2.0 * rng.standard_normal(N))
        assert isinstance(result.unavailable.get("p_amplitude_change_percent"), str)

    def test_fast_rhythm(self):
        beats = np.arange(1, 60) * 500
        x = np.zeros(beats[-1] + 900)
        for beat in beats:
            x[beat - 30 : beat + 31] += np.hanning(61)
        result = compare(x, reference=x, beats=beats)
        assert "100 beats per minute" in result.unavailable["t_shift_ms"]
        assert result.values["r_shift_ms"] == 0

    def test_too_few_beats(self):
        assert "at least 3" in compare_average_beats(build(), build(), FS, BEATS[:2], 0)
        assert "annotations" in compare_average_beats(build(), build(), FS, None, 0)

    def test_unrelated_output(self, rng):
        text = compare_average_beats(build(), rng.standard_normal(N), FS, BEATS, 0)
        assert "do not match" in text

    def test_low_sampling_frequency(self):
        assert "too low" in compare_average_beats(np.arange(200.0), np.arange(200.0), 10.0,
                                                  np.arange(10, 190, 9), 0)


class TestFiltersOnCleanEcg:
    """What filtering does to an ECG without any noise. The known effects must be found."""

    def run(self, name, **params):
        ecg = generate_ecg({"duration_s": 60.0})
        x = ecg.channel(0)
        result = ALGORITHMS.get(name).process(x, ecg.fs, params)
        known = 0 if result.delay_samples is None else round(result.delay_samples)
        report = evaluate(result.output, ecg.fs, expected_lag=known, reference=x,
                          reference_kind="synthetic_clean",
                          beats=ecg.beat_samples(), normal_beats=ecg.beat_samples(), unprocessed=x,
                          config=EvaluationConfig(edge_exclusion_s=5.0))
        assert report.values["snr_improvement_db"] is None
        assert "pure distortion" in report.unavailable["snr_improvement_db"]
        return report.values

    def test_low_pass_lowers_and_widens_the_qrs_complex(self):
        wide, narrow = (self.run("butterworth", band="lowpass", high_hz=f) for f in (40.0, 15.0))
        assert narrow["qrs_amplitude_error_percent"] < -30
        assert narrow["qrs_width_change_ms"] > 10
        assert abs(wide["qrs_amplitude_error_percent"]) < 3
        assert abs(wide["qrs_width_change_ms"]) < 2
        assert narrow["rmse"] > 5 * wide["rmse"]

    def test_causal_high_pass_moves_the_st_level_and_zero_phase_does_not(self):
        options = {"band": "highpass", "low_hz": 0.5, "order": 2}
        causal = self.run("butterworth", mode="causal", **options)
        offline = self.run("butterworth", mode="zero_phase", **options)
        assert abs(causal["st_level_change"]) > 10 * abs(offline["st_level_change"])
        assert abs(causal["t_amplitude_change_percent"]) > 10
        assert abs(offline["t_amplitude_change_percent"]) < 1

    def test_higher_cutoff_harms_the_slow_waves_more(self):
        loss = [abs(self.run("butterworth", band="highpass", low_hz=f, mode="causal", order=2)
                    ["st_level_change"]) for f in (0.05, 0.5)]
        assert loss[1] > 5 * loss[0]

    def test_causal_low_pass_delays_the_peak_by_its_group_delay(self):
        options = {"band": "lowpass", "high_hz": 40.0, "mode": "causal"}
        delay = ALGORITHMS.get("bessel").group_delay(options, 360.0, np.array([10.0]))[0]
        shift = self.run("bessel", **options)["r_shift_ms"]
        assert shift == pytest.approx(1e3 * delay / 360, abs=0.3)
        assert abs(self.run("bessel", **options | {"mode": "zero_phase"})["r_shift_ms"]) < 0.1

    def test_linear_phase_filter_only_delays(self):
        values = self.run("fir", band="lowpass", high_hz=60.0, order=600, mode="causal")
        assert values["lag_ms"] == pytest.approx(1e3 * 300 / 360, abs=1e-6)
        assert values["r_shift_ms"] == pytest.approx(1e3 * 300 / 360, abs=0.05)
        assert abs(values["t_amplitude_change_percent"]) < 0.5
        assert abs(values["r_amplitude_change_percent"]) < 1
        assert values["rmse"] > 20 * values["rmse_aligned"]


@pytest.mark.parametrize("end", [slice(None, 100), slice(-100, None)])
def test_boundary_error_is_reported_apart(ecg, end):
    x = ecg.channel(0)
    damaged = x.copy()
    damaged[end] += 1.0
    report = evaluate(damaged, ecg.fs, reference=x, reference_kind="synthetic_clean",
                      beats=ecg.beat_samples(), config=EvaluationConfig(edge_exclusion_s=1.0))
    assert report.values["rmse"] == 0
    assert report.values["edge_rmse"] == pytest.approx(math.sqrt(100 / 720))
    whole = evaluate(damaged, ecg.fs, reference=x, reference_kind="synthetic_clean", beats=None,
                     config=EvaluationConfig(edge_exclusion_s=0.0))
    assert "No time" in whole.unavailable["edge_rmse"]


def test_snr_improvement_is_the_difference(ecg, rng):
    x = ecg.channel(0)
    noise = rng.standard_normal(x.size)
    report = evaluate(x + 0.1 * noise, ecg.fs, reference=x, reference_kind="synthetic_clean",
                      beats=None, unprocessed=x + noise)
    assert report.values["snr_improvement_db"] == pytest.approx(20)
    none = evaluate(x, ecg.fs, reference=None, reference_kind="none", beats=None, unprocessed=x)
    assert none.values["snr_improvement_db"] is None
