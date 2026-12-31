import numpy as np
import pytest

from research_engine.core import InvalidParameterError
from research_engine.data import generate_ecg
from research_engine.noise_models import NoiseConfig, generate_noise
from research_engine.quality_assessment import (
    FEATURES,
    QualityConfig,
    QualityRule,
    confusion,
    flag_windows,
    quality_windows,
    screen_features,
)

FS = 360.0


def whole(x, reference=None, seconds=None, **options):
    config = QualityConfig(window_s=seconds or x.size / FS, step_s=1, **options)
    return quality_windows(x, FS, config, reference)[0].features


def test_gaussian_noise_has_known_moments(rng):
    f = whole(0.2 * rng.standard_normal(36000))
    assert f["kurtosis"] == pytest.approx(3.0, abs=0.1)
    assert f["skewness"] == pytest.approx(0.0, abs=0.05)
    assert f["sd"] == pytest.approx(0.2, rel=0.02)
    assert f["noise_sigma"] == pytest.approx(0.2, rel=0.03)
    # Flat spectrum: ratios equal ratios of bandwidths.
    assert f["qrs_power_ratio"] == pytest.approx(10 / 35, abs=0.03)
    assert f["high_frequency_ratio"] == pytest.approx(140 / 179.5, abs=0.02)


def test_mains_ratio_equals_the_power_share():
    t = np.arange(3600) / FS
    x = np.sin(2 * np.pi * 60 * t) + 2 * np.sin(2 * np.pi * 10 * t)
    assert whole(x, mains_hz=60)["mains_ratio"] == pytest.approx(1 / 5, abs=1e-6)
    assert whole(x, mains_hz=50)["mains_ratio"] == pytest.approx(0, abs=1e-9)
    assert whole(x, mains_hz=180)["mains_ratio"] is None


def test_baseline_indicators_respond_to_drift(ecg):
    x = ecg.channel(0)
    drift = np.sqrt(2) * 0.3 * np.sin(2 * np.pi * 0.1 * np.arange(x.size) / FS)
    clean, drifting = whole(x), whole(x + drift)
    assert drifting["baseline_sd"] == pytest.approx(0.3, rel=0.05)
    assert drifting["baseline_power_ratio"] < clean["baseline_power_ratio"] - 0.3
    assert drifting["noise_sigma"] == pytest.approx(clean["noise_sigma"], abs=1e-3)


def test_flat_and_clipped_samples(rng):
    x = rng.standard_normal(3600)
    x[1000:1720] = 0.123
    assert whole(x)["flat_fraction"] == pytest.approx(0.2)
    clipped = np.clip(np.sin(2 * np.pi * np.arange(3600) / FS), -0.5, 0.5)
    expected = np.mean(np.abs(clipped) == 0.5)
    assert whole(clipped)["clipped_fraction"] == pytest.approx(expected)
    assert whole(np.sin(np.arange(3600) / 9))["clipped_fraction"] == 0


def test_true_snr(ecg, rng):
    x = ecg.channel(0)
    noise = 0.1 * rng.standard_normal(x.size)
    assert whole(x + noise, x)["snr_db"] == pytest.approx(10 * np.log10(np.var(x) / np.var(noise)))
    assert whole(x + noise)["snr_db"] is None


def test_short_windows_withhold_low_frequency_ratios(ecg):
    f = quality_windows(ecg.channel(0), FS, QualityConfig(window_s=1, step_s=1))[0].features
    assert f["baseline_power_ratio"] is None
    assert f["qrs_power_ratio"] is None
    assert f["kurtosis"] is not None


def test_window_layout(ecg):
    windows = quality_windows(ecg.channel(0), FS, QualityConfig(window_s=10, step_s=5))
    assert [(w.start_s, w.end_s) for w in windows] == [(0, 10), (5, 15), (10, 20), (15, 25),
                                                       (20, 30)]
    assert set(windows[0].features) == set(FEATURES)
    with pytest.raises(InvalidParameterError, match="longer"):
        quality_windows(ecg.channel(0), FS, QualityConfig(window_s=31))


def test_rules():
    x = generate_ecg({"duration_s": 20}).channel(0)
    windows = quality_windows(x, FS, QualityConfig(window_s=10, step_s=10))
    assert flag_windows(windows, []) == [False, False]
    assert flag_windows(windows, [QualityRule(feature="sd", operator="above", threshold=0)]) == [
        True, True]
    unknown_snr = QualityRule(feature="snr_db", operator="below", threshold=5)
    assert flag_windows(windows, [unknown_snr]) == [None, None]
    with pytest.raises(InvalidParameterError):
        flag_windows(windows, [QualityRule(feature="magic", operator="below", threshold=5)])


class TestScreening:
    @pytest.fixture
    def windows(self):
        """Noise only in the second half, like the alternating layout of NSTDB."""
        x = generate_ecg({"duration_s": 120}).channel(0)
        noise = generate_noise(x, FS, NoiseConfig(
            components=[{"type": "emg", "onset_s": 60}], target_snr_db=3), 1).noise
        return quality_windows(x + noise, FS, QualityConfig(window_s=10, step_s=10), x)

    def test_relevant_features_rank_first(self, windows):
        results = {item.feature: item for item in screen_features(windows, 10)}
        assert results["noise_sigma"].auc == 1.0
        assert results["noise_sigma"].direction == "high"
        assert results["kurtosis"].direction == "low"
        assert results["noise_sigma"].n_low_quality == 6
        assert "snr_db" not in results  # the label itself must never be a predictor

    def test_noise_free_windows_count_as_high_quality(self, windows):
        rule = QualityRule(feature="kurtosis", operator="below", threshold=0)
        table = confusion(windows, flag_windows(windows, [rule]), 10)
        assert (table["missed"], table["correct_pass"]) == (6, 6)
        assert table["sensitivity"] == 0

    def test_a_constant_offset_is_not_noise(self, ecg):
        """NSTDB records lie 5.12 mV below their originals. Rounding must not read as 290 dB."""
        clean = ecg.channel(0)
        noisy = clean - 5.12
        noisy[5400:] += 0.1 * np.random.default_rng(0).standard_normal(5400)
        windows = quality_windows(noisy, FS, QualityConfig(window_s=5, step_s=5), clean)
        assert [window.noise_free for window in windows] == [True] * 3 + [False] * 3
        assert [window.features["snr_db"] is None for window in windows] == [True] * 3 + [False] * 3

    def test_requires_a_reference(self, ecg):
        windows = quality_windows(ecg.channel(0), FS, QualityConfig())
        with pytest.raises(InvalidParameterError, match="clean reference"):
            screen_features(windows, 10)

    def test_single_class_has_no_auc(self, windows):
        assert all(item.auc is None for item in screen_features(windows, -50))

    def test_an_indicator_without_separation_has_no_direction(self, windows):
        for window in windows:
            window.features["kurtosis"] = 3.0
        result = {item.feature: item for item in screen_features(windows, 10)}["kurtosis"]
        assert (result.auc, result.direction, result.spearman_with_snr) == (0.5, None, None)
