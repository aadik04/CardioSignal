import numpy as np
import pytest
from scipy import stats

from research_engine.core import InvalidParameterError
from research_engine.evaluation import Observation, compare_to_baseline, summarise
from research_engine.evaluation.statistics import holm


def observations(values, recording=None):
    """values[method] is a list; entry k belongs to recording k unless one is given."""
    return [Observation(recording or f"r{k}", k, method, value)
            for method, series in values.items() for k, value in enumerate(series)]


def test_summary_matches_scipy():
    x = [1.0, 2.0, 4.0, 8.0]
    s = summarise(x)
    low, high = stats.t.interval(0.95, 3, loc=np.mean(x), scale=stats.sem(x))
    assert (s.mean, s.sd) == pytest.approx((3.75, np.std(x, ddof=1)))
    assert (s.ci_low, s.ci_high) == pytest.approx((low, high))


def test_single_value_has_no_spread():
    s = summarise([3.0])
    assert s.sd is s.ci_low is s.ci_high is None


def test_confidence_interval_coverage(rng):
    hits = sum(
        s.ci_low <= 5 <= s.ci_high
        for s in (summarise(rng.normal(5, 2, 8).tolist()) for _ in range(4000))
    )
    assert hits / 4000 == pytest.approx(0.95, abs=0.012)


def test_paired_tests_match_scipy(rng):
    a, b = rng.normal(0, 1, 15), rng.normal(0.5, 1, 15)
    [result] = compare_to_baseline(observations({"base": a, "new": b}), "base")
    assert result.unit == "recording"
    assert result.mean_difference == pytest.approx(np.mean(b - a))
    assert result.t_test_p == pytest.approx(stats.ttest_rel(b, a).pvalue)
    assert result.wilcoxon_p == pytest.approx(stats.wilcoxon(b, a).pvalue)
    assert result.effect_size_dz == pytest.approx(np.mean(b - a) / np.std(b - a, ddof=1))


def test_seeds_are_not_counted_as_recordings(rng):
    """100 seeds on 2 recordings are 2 independent units, not 200."""
    items = [Observation(f"r{r}", s, m, r + (m == "new") * 0.5 + rng.normal(0, 0.1))
             for r in range(2) for s in range(100) for m in ("base", "new")]
    [result] = compare_to_baseline(items, "base")
    assert result.n == 2
    assert result.unit == "recording"


def test_single_recording_is_labelled(rng):
    values = {"base": rng.normal(0, 1, 12), "new": rng.normal(1, 1, 12)}
    [result] = compare_to_baseline(observations(values, recording="only"), "base")
    assert result.unit == "seed"
    assert any("does not generalise" in note for note in result.notes)


def test_missing_runs_are_reported():
    items = observations({"base": [1, 2, 3, 4], "new": [2, 3, 5]})
    [result] = compare_to_baseline(items, "base")
    assert result.n == 3
    assert any("left out" in note for note in result.notes)


def test_small_and_degenerate_samples():
    [constant] = compare_to_baseline(observations({"base": [1, 2, 3], "new": [2, 3, 4]}), "base")
    assert constant.t_test_p is None
    [single] = compare_to_baseline(observations({"base": [1], "new": [2]}), "base")
    assert single.n == 1
    assert single.t_test_p is None
    [small] = compare_to_baseline(observations({"base": [1, 2, 3], "new": [2, 4, 3.5]}), "base")
    assert any("cannot reach" in note for note in small.notes)


def test_five_units_really_cannot_be_significant():
    assert stats.wilcoxon([1, 2, 3, 4, 5]).pvalue > 0.05
    assert stats.wilcoxon([1, 2, 3, 4, 5, 6]).pvalue < 0.05


def test_holm_worked_example():
    assert holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])


def test_unknown_baseline():
    with pytest.raises(InvalidParameterError):
        compare_to_baseline(observations({"a": [1, 2]}), "b")


def test_quartiles_by_hand():
    """Linear interpolation: the quartiles of 1, 2, 3, 4 lie at 1.75, 2.5 and 3.25."""
    summary = summarise([4, 1, 3, 2])
    assert (summary.q1, summary.median, summary.q3) == (1.75, 2.5, 3.25)
    single = summarise([5])
    assert (single.q1, single.median, single.q3) == (5, 5, 5)


def test_pairs_consist_of_identical_inputs():
    """Segments of one recording are averaged, and a segment without partner is left out."""
    data = [Observation("r1", 1, "base", 1.0, "s1"), Observation("r1", 1, "base", 50.0, "s2"),
            Observation("r1", 1, "new", 3.0, "s1"),
            Observation("r2", 1, "base", 1.0, "s1"), Observation("r2", 1, "new", 5.0, "s1")]
    [comparison] = compare_to_baseline(data, "base")
    assert comparison.n == 2
    assert comparison.mean_difference == 3.0  # 2 and 4
