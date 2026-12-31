"""Unusual input that once led to a crash, a wrong number or a misleading message.

Expected values come from the definition of the quantity, not from the implementation.
"""

from dataclasses import replace
from decimal import Decimal, getcontext

import numpy as np
import pytest
import scipy.signal as sps
from pydantic import ValidationError

from research_engine.adaptive import ReferenceConfig
from research_engine.adaptive.validity import examine_reference
from research_engine.core import (
    ALGORITHMS,
    DataImportError,
    InvalidParameterError,
    NumericalInstabilityError,
)
from research_engine.data import generate_ecg, load_csv, load_wfdb, record_files
from research_engine.evaluation.spectral import spectrogram
from research_engine.experiments import (
    ExperimentConfig,
    facts_of,
    resolve_design,
    review_design,
)
from research_engine.filtering.common import rounding_share
from research_engine.noise_models import NOISE_MODELS, NoiseConfig, generate_noise
from research_engine.quality_assessment import (
    QualityConfig,
    QualityRule,
    confusion,
    flag_windows,
    quality_windows,
    screen_features,
)
from research_engine.visualization import Trace, waveform_figure
from research_engine.visualization.decimate import minmax_indices

FS = 360.0


# Rounding of filters


def exact_sosfilt(sos, x, digits=60):
    """Direct form II transposed in decimal arithmetic."""
    getcontext().prec = digits
    y = [Decimal(float(value)) for value in x]
    for section in sos:
        b0, b1, b2, _, a1, a2 = (Decimal(float(value)) for value in section)
        s1 = s2 = Decimal(0)
        for index, value in enumerate(y):
            out = b0 * value + s1
            s1, s2 = b1 * value - a1 * out + s2, b2 * value - a2 * out
            y[index] = out
    return np.array([float(value) for value in y])


@pytest.mark.parametrize(("order", "usable"), [(4, True), (12, False)])
def test_measured_rounding_agrees_with_exact_arithmetic(order, usable, rng):
    sos = sps.butter(order, [0.05, 150], "bandstop", fs=FS, output="sos")
    x = rng.standard_normal(2000)
    exact = exact_sosfilt(sos, x)
    error = np.max(np.abs(sps.sosfilt(sos, x) - exact)) / np.max(np.abs(exact))
    assert bool(error < 1e-6) == usable
    assert (rounding_share(sos) < 1e-6) == usable


def test_a_filter_that_consists_of_rounding_errors_is_refused(rng):
    x = rng.standard_normal(3600)
    wide = {"band": "bandstop", "low_hz": 0.05, "high_hz": 150.0}
    butterworth = ALGORITHMS.get("butterworth")
    with pytest.raises(NumericalInstabilityError, match="Lower the order"):
        butterworth.process(x, FS, wide | {"order": 12})
    assert not any("Rounding" in text
                   for text in butterworth.process(x, FS, wide | {"order": 4}).warnings)
    assert any("Rounding errors" in text for text in butterworth.process(
        x, FS, {"band": "bandstop", "low_hz": 0.5, "high_hz": 100.0, "order": 10}).warnings)


# Wavelet


def test_hard_thresholding_removes_a_level_of_pure_noise():
    """BayesShrink sets the threshold to the largest coefficient if a level holds no signal."""
    x = np.random.default_rng(2).standard_normal(4096)
    options = {"threshold_rule": "bayes", "level": 1, "wavelet": "db1"}
    hard = ALGORITHMS.get("wavelet").process(x, FS, options | {"shrinkage": "hard"}).output
    pairs = x.reshape(-1, 2)
    # Without details, the Haar transform leaves the mean of every pair.
    assert hard == pytest.approx(np.repeat(pairs.mean(axis=1), 2), abs=1e-12)


# Parameters and noise


def test_an_integer_beyond_double_precision_is_no_crash():
    with pytest.raises(InvalidParameterError, match="finite"):
        generate_ecg({"duration_s": 10**400})


@pytest.mark.parametrize("n", [2, 3, 4, 28])
def test_muscle_noise_of_a_few_samples(n):
    model = NOISE_MODELS["emg"]
    noise, _ = model.generate(n, 45.0, model.resolve({}), np.random.default_rng(1))
    assert noise.shape == (n,)
    assert np.isfinite(noise).all()


def test_a_component_shorter_than_two_samples_is_named_as_such():
    config = NoiseConfig(label="n", components=[{"type": "gaussian", "duration_s": 0.001}])
    with pytest.raises(InvalidParameterError, match="less than two samples"):
        generate_noise(np.sin(np.arange(3600) / 9), FS, config, 1)


# Spectra, references and quality


@pytest.mark.parametrize("n", [100, 103, 139])
def test_spectrogram_without_overlap_needs_one_window_only(n):
    fs = 100.0
    view = spectrogram(np.sin(2 * np.pi * 10 * np.arange(n) / fs), fs, segment_s=1, overlap=0)
    assert view.times.size > 0
    assert view.times.min() >= 0
    assert view.times.max() <= n / fs
    peaks = view.frequencies[np.argmax(view.values, axis=0)]
    assert peaks == pytest.approx(10)


def test_reference_that_cannot_be_examined_gets_no_verdict():
    x = np.sin(np.arange(20) / 3)
    result = examine_reference(x, x[::-1].copy(), 100.0)
    assert result.related is None
    assert result.contains_heartbeat is None
    assert any("too short" in text for text in result.findings)


def test_reference_without_a_common_frequency_gets_no_verdict():
    """Both signals only alternate from sample to sample, far below 0.5 Hz of bandwidth."""
    x = np.random.default_rng(1).standard_normal(40)
    result = examine_reference(x, x[::-1].copy(), 0.9)
    assert result.related is None
    assert any("cannot be tested" in text for text in result.findings)


def test_baseline_needs_frequencies_above_it():
    windows = quality_windows(np.random.default_rng(0).standard_normal(200), 1.0,
                              QualityConfig(window_s=50, step_s=50), None)
    assert all(window.features["baseline_ratio"] is None for window in windows)
    with pytest.raises(InvalidParameterError, match="fewer than two samples"):
        quality_windows(np.arange(200.0), 1.0, QualityConfig(window_s=1, step_s=1), None)


def test_windows_without_a_known_snr_are_left_out_of_the_screening(rng):
    """The first 10 s of the reference are constant, so their SNR is undefined."""
    fs = 100.0
    clean = np.concatenate([np.zeros(1000), np.sin(2 * np.pi * np.arange(3000) / fs)])
    scale = np.repeat([1.0, 0.1, 1.0, 0.1], 1000)
    noisy = clean + scale * rng.standard_normal(4000)
    windows = quality_windows(noisy, fs, QualityConfig(window_s=10, step_s=10), clean)
    assert [window.features["snr_db"] is None for window in windows] == [True, False, False, False]
    rows = screen_features(windows, 5.0)
    assert {row.n_windows for row in rows if row.auc is not None} == {3}
    rule = QualityRule(feature="high_frequency_ratio", operator="above", threshold=1e-9)
    table = confusion(windows, flag_windows(windows, [rule]), 5.0)
    assert (table["true_flag"], table["false_flag"], table["undecided"]) == (1, 2, 1)


# Import


def test_an_empty_line_without_time_column_is_refused():
    with pytest.raises(DataImportError, match="Line 5 is empty"):
        load_csv(b"ecg\n1\n2\n3\n\n4\n5\n", name="a", fs=100)
    # At the end, or with time stamps, nothing is lost.
    assert load_csv(b"ecg\n1\n2\n3\n\n\n", name="a", fs=100).n_samples == 3
    assert load_csv(b"time (s),ecg\n0,1\n0.01,2\n\n0.02,3\n", name="a").n_samples == 3


def test_an_open_quotation_mark_is_an_import_error():
    with pytest.raises(DataImportError, match="quotation mark"):
        load_csv(b'ecg\n1\n"2\n3\n4\n', name="a", fs=100)


def test_a_decimal_comma_without_header_is_reported():
    rows = "\n".join(f"0,{value}" for value in (12, 25, 7, 90, 41, 3))
    assert any("decimal sign" in text for text in load_csv(rows.encode(), name="a", fs=9).warnings)
    named = load_csv(("a,b\n" + rows).encode(), name="a", fs=9)
    assert not any("decimal sign" in text for text in named.warnings)


def test_a_counter_is_reported_as_no_signal():
    text = "sample,ecg\n" + "\n".join(f"{n},{np.sin(n):.4f}" for n in range(50))
    remarks = [item for item in load_csv(text.encode(), name="a", fs=9).warnings
               if "equal steps" in item]
    assert len(remarks) == 1
    assert "sample" in remarks[0]


def test_record_files_have_the_names_of_the_header(tmp_path):
    (tmp_path / "rec.hea").write_text("rec 1 100 4\nother.dat 16 200 16 0 0 0 0 I\n")
    np.array([200, 400, 0, -200], dtype="<i2").tofile(tmp_path / "other.dat")
    (tmp_path / "unrelated.dat").write_bytes(b"x")
    assert load_wfdb(tmp_path, "rec").channel(0).tolist() == [1, 2, 0, -1]
    assert [path.name for path in record_files(tmp_path, "rec")] == ["other.dat", "rec.hea"]


def test_channels_with_the_same_name_are_judged_one_by_one(tmp_path):
    """The first channel states a gain without a unit, the second one no gain."""
    (tmp_path / "r.hea").write_text(
        "r 2 100 4\nr.dat 16 200 16 0 0 0 0 ECG\nr.dat 16 0 16 0 0 0 0 ECG\n")
    np.array([200, 1, 400, 2, 0, 3, 200, 4], dtype="<i2").tofile(tmp_path / "r.dat")
    recording = load_wfdb(tmp_path, "r")
    assert recording.units == ("mV", "unknown")
    [step] = [item for item in recording.provenance if item["operation"] == "import_wfdb"]
    assert step["units_by_format_default"] == ["ECG"]
    assert step["uncalibrated_channels"] == ["ECG"]


# Display


def test_a_short_gap_stays_visible_after_decimation():
    x = np.sin(np.arange(100_000) / 50)
    x[54_321:54_325] = np.nan
    values = x[minmax_indices(x, 2000)]
    assert values.size <= 2000
    assert np.isnan(values).any()
    assert np.nanmax(values) == np.nanmax(x)


def test_names_with_formula_signs_can_be_drawn_and_exports_repeat():
    traces = [Trace(label, np.sin(np.arange(720) / 9), "#257de0")
              for label in (r"$\frac{$", "_hidden", "a" * 120)]
    figures = [waveform_figure(traces, FS, "$", start_s=0, caption="$x_", file_format="svg")
               for _ in range(2)]
    assert figures[0] == figures[1]


# Designs


def design(**changes):
    return ExperimentConfig.model_validate({
        "name": "d", "recordings": [{"recording_id": "a"}],
        "methods": [{"label": "m", "steps": [{"algorithm": "identity"}]}]} | changes)


def test_a_metric_that_is_named_twice_counts_once():
    config = design(evaluation={"metrics": ["rmse", "mae", "rmse"]})
    assert resolve_design(config).evaluation.metrics == ["rmse", "mae"]


def test_one_person_stated_as_several_sources_is_reported():
    ecg = generate_ecg({"duration_s": 12})
    facts = {"a": facts_of(ecg, "a")}
    parts = [{"recording_id": "a", "end_s": 6, "source": "one"},
             {"recording_id": "a", "start_s": 6, "source": "two"}]
    texts = [item.text for item in review_design(design(recordings=parts), facts)]
    assert any("count as 2 independent sources" in text for text in texts)
    same = [part | {"source": "one"} for part in parts]
    texts = [item.text for item in review_design(design(recordings=same), facts)]
    assert not any("independent sources, because" in text for text in texts)


def test_noise_on_top_of_noise_is_reported():
    """NSTDB records contain noise already, although nothing in the file says how much."""
    ecg = generate_ecg({"duration_s": 12})
    emg = {"label": "emg", "target_snr_db": 5, "components": [{"type": "emg"}]}
    texts = [item.text for item in review_design(design(noise_conditions=[emg]),
                                                 {"a": facts_of(ecg, "a")})]
    assert not any("already contain" in text for text in texts)
    # The same record as it comes from the database, without its clean original.
    record = facts_of(replace(ecg, name="118e06"), "a", "nstdb")
    texts = [item.text for item in review_design(
        design(noise_conditions=[emg]), {"a": record})]
    assert any("already contain added noise" in text for text in texts)


@pytest.mark.parametrize("value", [float("inf"), float("nan")])
def test_a_reference_path_must_be_finite(value):
    with pytest.raises(ValidationError, match="finite"):
        ReferenceConfig(kind="simulated_sensor", path=[1.0, value])
