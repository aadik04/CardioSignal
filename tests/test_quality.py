import numpy as np
import pytest
from pydantic import ValidationError

from research_engine.core import InvalidParameterError
from research_engine.data import generate_ecg
from research_engine.noise_models import NoiseConfig, generate_noise
from research_engine.quality_assessment import (
    FEATURES,
    QualityConfig,
    QualityRule,
    QualityWindow,
    ScoreComponent,
    ScoreConfig,
    confusion,
    flag_windows,
    quality_windows,
    score_windows,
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


class TestNoiseIndicators:
    """Indicators with values that follow from the construction of the signal."""

    T = np.arange(7200) / FS

    def test_baseline_ratio_is_the_ratio_of_the_two_deviations(self):
        x = 0.3 * np.sin(2 * np.pi * 0.1 * self.T) + 0.5 * np.sin(2 * np.pi * 10 * self.T)
        assert whole(x)["baseline_ratio"] == pytest.approx(0.6, rel=0.05)

    def test_step_ratio_reacts_to_a_jump_but_not_to_drift(self, ecg):
        x = ecg.channel(0)[:7200]
        quiet = whole(x)["step_ratio"]
        slow = whole(x + 0.5 * np.sin(2 * np.pi * 0.05 * self.T))["step_ratio"]
        jump = whole(x + 1.0 * (self.T > 10))["step_ratio"]
        assert jump > 3 * quiet
        assert slow < 0.6 * jump

    def test_broadband_ratio_leaves_out_the_mains(self, rng):
        noise = rng.standard_normal(7200)
        white = whole(noise)["broadband_ratio"]
        assert white == pytest.approx((180 - 40 - 6) / 180, abs=0.04)
        ten = np.sin(2 * np.pi * 10 * self.T)
        assert whole(ten + np.sin(2 * np.pi * 60 * self.T))["broadband_ratio"] < 1e-3

    def test_mains_excess_tells_a_line_from_broadband_noise(self, rng):
        noise = rng.standard_normal(7200)
        line = np.sin(2 * np.pi * 60 * self.T)
        assert abs(whole(noise)["mains_excess_db"]) < 3
        assert whole(noise + line)["mains_excess_db"] > 10
        assert whole(noise + line, mains_hz=50)["mains_excess_db"] < 3

    def test_missing_samples_are_counted_from_the_mask(self, ecg):
        x = ecg.channel(0)[:3600]
        missing = np.zeros(3600, dtype=bool)
        missing[:360] = True
        config = QualityConfig(window_s=10, step_s=10)
        assert quality_windows(x, FS, config, missing=missing)[0].features[
            "missing_fraction"] == pytest.approx(0.1)

    def test_ratios_do_not_depend_on_the_unit(self, ecg, rng):
        x = ecg.channel(0) + 0.05 * rng.standard_normal(ecg.channel(0).size)
        one, thousand = whole(x), whole(1000 * x)
        for name in ("baseline_ratio", "step_ratio", "slope_ratio", "broadband_ratio",
                     "mains_excess_db"):
            assert thousand[name] == pytest.approx(one[name], rel=1e-6), name

    def test_every_indicator_is_explained(self):
        for spec in FEATURES.values():
            assert all((spec.formula, spec.meaning, spec.detects, spec.limitation)), spec.id


class TestScore:
    def window(self, **values):
        return QualityWindow(0.0, 5.0, dict.fromkeys(FEATURES) | values)

    CONFIG = ScoreConfig(components=[
        ScoreComponent(feature="baseline_ratio", good=0.0, poor=2.0, weight=3),
        ScoreComponent(feature="kurtosis", good=10.0, poor=5.0, weight=1)])

    def test_hand_calculated_mean(self):
        score = score_windows([self.window(baseline_ratio=0.5, kurtosis=6.0)], self.CONFIG)[0]
        assert score.qualities == pytest.approx({"baseline_ratio": 0.75, "kurtosis": 0.2})
        assert score.value == pytest.approx((3 * 0.75 + 0.2) / 4)
        assert score.weakest == "kurtosis"

    def test_values_beyond_the_ends_are_limited(self):
        score = score_windows([self.window(baseline_ratio=9.0, kurtosis=50.0)], self.CONFIG)[0]
        assert score.qualities == {"baseline_ratio": 0.0, "kurtosis": 1.0}

    def test_lowest_does_not_hide_one_poor_property(self):
        config = self.CONFIG.model_copy(update={"combine": "lowest"})
        score = score_windows([self.window(baseline_ratio=9.0, kurtosis=50.0)], config)[0]
        assert score.value == 0.0

    def test_a_missing_component_leaves_no_score(self):
        score = score_windows([self.window(baseline_ratio=0.5)], self.CONFIG)[0]
        assert score.value is None
        assert score.missing == ("kurtosis",)
        assert score.qualities["baseline_ratio"] == 0.75

    def test_noise_lowers_the_default_score(self, ecg, rng):
        x = ecg.channel(0)
        config = QualityConfig(window_s=8, step_s=8)
        clean, noisy = (np.mean([item.value for item in score_windows(
            quality_windows(signal, FS, config), ScoreConfig())])
            for signal in (x, x + 0.1 * rng.standard_normal(x.size)))
        assert 0 <= noisy < clean <= 1

    @pytest.mark.parametrize("component", [
        {"feature": "unknown", "good": 0, "poor": 1}, {"feature": "sd", "good": 1, "poor": 1},
        {"feature": "snr_db", "good": 1, "poor": 0},
        {"feature": "sd", "good": 0, "poor": 1, "weight": 0},
        {"feature": "sd", "good": float("nan"), "poor": 1}])
    def test_invalid_components(self, component):
        with pytest.raises(ValidationError):
            ScoreConfig(components=[component])

    def test_an_indicator_enters_once(self):
        item = {"feature": "sd", "good": 0, "poor": 1}
        with pytest.raises(ValueError, match="only once"):
            ScoreConfig(components=[item, item])
