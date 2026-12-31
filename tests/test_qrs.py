from itertools import combinations, permutations

import numpy as np
import pytest
from wfdb import processing

from research_engine.data import generate_ecg
from research_engine.evaluation import compare_beats, detect_qrs, match_beats


def array(*values):
    return np.array(values, dtype=np.int64)


def test_hand_worked_example():
    reference = array(100, 200, 300, 400)
    detected = array(103, 198, 250, 405, 480)  # 300 missed; 250 and 480 are false
    result = compare_beats(reference, detected, 100.0, tolerance_ms=100)
    assert (result.true_positives, result.false_negatives, result.false_positives) == (3, 1, 2)
    assert result.sensitivity == pytest.approx(0.75)
    assert result.positive_predictive_value == pytest.approx(0.6)
    assert result.f1 == pytest.approx(2 / 3)
    assert result.mean_timing_error_ms == pytest.approx(20.0)  # (3 - 2 + 5) / 3 samples
    assert result.mean_absolute_timing_error_ms == pytest.approx(100 / 3)


def test_double_detection_is_one_false_positive():
    result = compare_beats(array(100), array(98, 101), 100.0, tolerance_ms=100)
    assert (result.true_positives, result.false_positives) == (1, 1)
    assert result.mean_timing_error_ms == pytest.approx(10.0)  # the nearer one is matched


@pytest.mark.parametrize("seed", range(30))
def test_matching_is_optimal(seed):
    """Compare with exhaustive search over every possible assignment."""
    rng = np.random.default_rng(seed)
    a = np.unique(rng.integers(0, 60, 5))
    b = np.unique(rng.integers(0, 60, 5))
    tolerance = 9
    best = (0, 0)
    for size in range(1, min(a.size, b.size) + 1):
        for left in combinations(range(a.size), size):
            for right in permutations(range(b.size), size):
                gaps = [abs(int(a[i]) - int(b[j])) for i, j in zip(left, right, strict=True)]
                if max(gaps) <= tolerance:
                    best = max(best, (size, -sum(gaps)))
    pairs = match_beats(a, b, tolerance)
    assert (len(pairs), -sum(abs(int(a[i]) - int(b[j])) for i, j in pairs)) == best


def test_agrees_with_the_wfdb_comparator(rng):
    reference = np.cumsum(rng.integers(200, 400, 200))
    jittered = (reference + rng.integers(-10, 11, 200))[rng.random(200) > 0.1]
    detected = np.sort(np.concatenate((jittered, reference[:10] + 100)))
    ours = compare_beats(reference, detected, 360.0, tolerance_ms=1000 * 50 / 360 + 1e-6)
    theirs = processing.compare_annotations(reference, detected, 50)
    assert (ours.true_positives, ours.false_positives, ours.false_negatives) == (
        theirs.tp, theirs.fp, theirs.fn)


def test_window_edges_do_not_create_errors():
    # The pair 99/101 straddles the window start and must not become a false positive.
    result = compare_beats(array(99, 200), array(101, 200), 100.0, tolerance_ms=100,
                           window=(100, 300))
    assert (result.true_positives, result.false_positives, result.false_negatives) == (1, 0, 0)


def test_empty_inputs():
    nothing = compare_beats(array(), array(), 100.0)
    assert nothing.sensitivity is nothing.positive_predictive_value is nothing.f1 is None
    missed = compare_beats(array(1, 500), array(), 100.0)
    assert missed.sensitivity == 0
    assert missed.positive_predictive_value is None


@pytest.mark.parametrize("fs", [250.0, 360.0, 500.0])
def test_detector_finds_every_clean_beat(fs):
    recording = generate_ecg({"fs": fs, "duration_s": 60})
    beats = recording.beat_samples()
    result = compare_beats(beats, detect_qrs(recording.channel(0), fs), fs,
                           window=(round(fs), recording.n_samples - round(fs)))
    assert result.f1 == 1.0
    assert result.mean_absolute_timing_error_ms < 5.0


def test_flat_signal_has_no_beats():
    assert detect_qrs(np.zeros(5000), 360.0).size == 0
