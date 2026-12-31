import numpy as np
import pytest

from research_engine.core import InvalidParameterError, InvalidSignalError
from research_engine.evaluation import (
    METRICS,
    EvaluationConfig,
    estimate_lag,
    evaluate,
    waveform_metrics,
)

FS = 360.0
T = np.arange(3600) / FS
S = np.sin(2 * np.pi * 5 * T)
ORTHOGONAL = np.cos(2 * np.pi * 5 * T)


def test_known_orthogonal_error():
    """s = sin, error = 0.1 cos: every metric has a closed form."""
    m = waveform_metrics(S, S + 0.1 * ORTHOGONAL, FS)
    assert m["snr_db"] == pytest.approx(20.0)
    assert m["rmse"] == pytest.approx(0.1 / np.sqrt(2))
    assert m["mae"] == pytest.approx(0.1 * 2 / np.pi, rel=1e-3)
    assert m["pearson_r"] == pytest.approx(1 / np.sqrt(1.01))
    assert m["prd_percent"] == pytest.approx(10.0)
    assert m["prdn_percent"] == pytest.approx(10.0)


def test_correlation_is_blind_to_gain_but_error_is_not():
    m = waveform_metrics(S, 0.5 * S, FS)
    assert m["pearson_r"] == pytest.approx(1.0)
    assert m["prdn_percent"] == pytest.approx(50.0)
    assert m["snr_db"] == pytest.approx(20 * np.log10(2))


def test_prdn_restates_snr(rng):
    m = waveform_metrics(S, S + 0.3 * rng.standard_normal(S.size), FS)
    assert m["prdn_percent"] == pytest.approx(100 * 10 ** (-m["snr_db"] / 20))


def test_dc_conventions():
    shifted = waveform_metrics(S + 2.0, S, FS, "remove_mean")
    assert shifted["rmse"] == pytest.approx(0.0, abs=1e-12)
    raw = waveform_metrics(S + 2.0, S, FS, "raw")
    assert raw["rmse"] == pytest.approx(2.0)
    # An offset in the reference flatters PRD but not PRDN.
    with_offset = waveform_metrics(S + 2.0, S + 2.0 + 0.1 * ORTHOGONAL, FS)
    assert with_offset["prd_percent"] == pytest.approx(10 * np.sqrt(0.5 / 4.5))
    assert with_offset["prdn_percent"] == pytest.approx(10.0)


def test_metrics_match_numpy(rng):
    a, b = rng.standard_normal(1000), rng.standard_normal(1000)
    m = waveform_metrics(a, b, FS, "raw")
    assert m["pearson_r"] == pytest.approx(np.corrcoef(a, b)[0, 1])
    assert m["rmse"] == pytest.approx(np.sqrt(np.mean((a - b) ** 2)))
    assert m["mae"] == pytest.approx(np.mean(np.abs(a - b)))


def test_perfect_output_has_no_finite_snr():
    m = waveform_metrics(S, S.copy(), FS)
    assert m["snr_db"] is None
    assert m["rmse"] == 0


def test_undefined_cases():
    assert waveform_metrics(S, np.zeros(S.size), FS)["pearson_r"] is None
    with pytest.raises(InvalidSignalError, match="constant"):
        waveform_metrics(np.ones(100), S[:100], FS)
    with pytest.raises(InvalidSignalError, match="length"):
        waveform_metrics(S, S[:-1], FS)


@pytest.mark.parametrize("shift", [-40, -1, 0, 1, 25])
def test_lag_recovers_a_known_shift(ecg, shift):
    x = ecg.channel(0)
    shifted = np.roll(x, shift)
    assert estimate_lag(x, shifted, 180) == shift
    m = waveform_metrics(x[100:-100], shifted[100:-100], FS)
    assert m["lag_ms"] == pytest.approx(1e3 * shift / FS)
    assert m["rmse_aligned"] < 1e-12


class TestEvaluate:
    def test_no_reference_means_no_reconstruction_error(self, ecg):
        report = evaluate(ecg.channel(0), FS, reference=None, reference_kind="none",
                          beats=ecg.beat_samples())
        for name, spec in METRICS.items():
            if "reference" in spec.requires:
                assert report.values[name] is None
                assert "clean reference" in report.unavailable[name]
        assert report.values["qrs_f1"] == 1.0

    def test_no_annotations_means_no_beat_metrics(self, ecg):
        report = evaluate(ecg.channel(0), FS, reference=ecg.channel(0),
                          reference_kind="synthetic_clean", beats=None)
        assert report.values["qrs_f1"] is None
        assert "annotations" in report.unavailable["qrs_f1"]
        assert "infinite" in report.unavailable["snr_db"]

    def test_declared_kind_must_match(self, ecg):
        with pytest.raises(InvalidParameterError, match="disagree"):
            evaluate(ecg.channel(0), FS, reference=ecg.channel(0), reference_kind="none",
                     beats=None)

    def test_edges_are_excluded(self, ecg):
        x = ecg.channel(0)
        y = x + 0.01 * np.cos(np.arange(x.size))
        y[:300] += 50.0
        report = evaluate(y, FS, reference=x, reference_kind="synthetic_clean", beats=None)
        assert report.window_s == (1.0, 29.0)
        assert report.values["rmse"] < 0.02

    def test_excluding_everything_is_refused(self, ecg):
        with pytest.raises(InvalidParameterError, match="less than one second"):
            evaluate(ecg.channel(0), FS, reference=None, reference_kind="none", beats=None,
                     config=EvaluationConfig(edge_exclusion_s=14.8))

    def test_qrs_region_metrics_localise_the_damage(self, ecg):
        x, beats = ecg.channel(0), ecg.beat_samples()
        y = x.copy()
        for beat in beats:
            y[max(0, beat - 18) : beat + 19] *= 0.8
        report = evaluate(y, FS, reference=x, reference_kind="synthetic_clean", beats=beats)
        assert report.values["qrs_amplitude_error_percent"] == pytest.approx(-20.0, abs=1e-6)
        assert report.values["qrs_rmse"] > 10 * report.values["non_qrs_rmse"]
        assert report.values["qrs_f1"] == 1.0  # detection is perfect although the shape is not

    def test_selected_metrics_only(self, ecg):
        report = evaluate(ecg.channel(0), FS, reference=None, reference_kind="none",
                          beats=ecg.beat_samples(), config=EvaluationConfig(metrics=["qrs_f1"]))
        assert list(report.values) == ["qrs_f1"]

    def test_band_powers_sum_to_the_variance(self, ecg):
        report = evaluate(ecg.channel(0), FS, reference=None, reference_kind="none", beats=None)
        total = sum(band["test_power"] for band in report.band_powers)
        assert total == pytest.approx(np.var(ecg.channel(0)[360:-360]), rel=0.05)


def test_errors_with_and_without_added_noise():
    fs, n = 100.0, 1000
    reference = np.sin(2 * np.pi * np.arange(n) / 100)
    error = np.tile([1.0, -1.0], n // 2)
    error[:500] *= 0.1
    active = np.arange(n) >= 500
    options = EvaluationConfig(edge_exclusion_s=0, metrics=["noisy_part_rmse", "quiet_part_rmse"])
    report = evaluate(reference + error, fs, reference=reference, beats=None,
                      reference_kind="synthetic_clean", config=options, noise_active=active)
    assert report.values["noisy_part_rmse"] == pytest.approx(1.0)
    assert report.values["quiet_part_rmse"] == pytest.approx(0.1)
    for mask in (None, np.zeros(n, dtype=bool), np.ones(n, dtype=bool)):
        report = evaluate(reference + error, fs, reference=reference, beats=None,
                          reference_kind="synthetic_clean", config=options, noise_active=mask)
        assert report.values["noisy_part_rmse"] is None
        assert "added" in report.unavailable["noisy_part_rmse"]
