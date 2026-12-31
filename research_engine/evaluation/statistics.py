"""Summaries and paired comparisons across runs.

The central hazard is pseudo-replication. Ten noise seeds on one recording are ten
measurements of the same heart; treating them as ten subjects gives far too small p-values.
Runs are therefore averaged within each recording before recordings are compared. If there is
only one recording, a test across seeds is still possible, but it supports statements about
noise realisations on that recording only, and the result says so.

``Observation.recording`` names the independent *source*. Files that come from one person or
one original recording must share it; see :mod:`research_engine.experiments.design`.

Comparisons are paired run by run: only runs in which both methods saw the identical input
(same segment, same seed) and both have a value enter. Averages over different sets of noise
would otherwise be compared as if they were paired.
"""

from __future__ import annotations

import math
from collections.abc import Hashable, Sequence
from dataclasses import dataclass, field

import numpy as np
from scipy import stats

from ..core import InvalidParameterError


@dataclass(frozen=True)
class Observation:
    """One metric value with the factors that identify it."""

    recording: Hashable
    seed: int
    method: str
    value: float
    #: Which input within the recording: file, channel and interval.
    segment: Hashable = None

    @property
    def input(self) -> tuple[Hashable, Hashable, int]:
        """Identifies the input signal. Two methods with the same one form a pair."""
        return self.recording, self.segment, self.seed


@dataclass
class Summary:
    n: int
    mean: float
    sd: float | None
    ci_low: float | None
    ci_high: float | None
    median: float
    minimum: float
    maximum: float
    #: Quartiles by linear interpolation (NumPy's default, type 7 of Hyndman and Fan 1996).
    q1: float
    q3: float


def summarise(values: Sequence[float], confidence: float = 0.95) -> Summary:
    """Mean, sample SD (n - 1), Student t confidence interval of the mean, and quartiles."""
    x = np.asarray(values, dtype=np.float64)
    if x.size == 0 or not np.isfinite(x).all():
        raise InvalidParameterError("A summary needs at least one finite value.")
    if not 0 < confidence < 1:
        raise InvalidParameterError("The confidence level must lie between 0 and 1.")
    mean = float(np.mean(x))
    sd = low = high = None
    if x.size > 1:
        sd = float(np.std(x, ddof=1))
        half = float(stats.t.ppf(0.5 + confidence / 2, x.size - 1)) * sd / math.sqrt(x.size)
        low, high = mean - half, mean + half
    q1, median, q3 = (float(value) for value in np.quantile(x, (0.25, 0.5, 0.75)))
    return Summary(int(x.size), mean, sd, low, high, median, float(x.min()), float(x.max()),
                   q1, q3)


@dataclass
class PairedComparison:
    """Difference ``method - baseline`` over matched units."""

    method: str
    baseline: str
    unit: str
    n: int
    mean_difference: float
    ci_low: float | None
    ci_high: float | None
    effect_size_dz: float | None
    shapiro_p: float | None
    t_test_p: float | None
    wilcoxon_p: float | None
    t_test_p_holm: float | None = None
    wilcoxon_p_holm: float | None = None
    notes: list[str] = field(default_factory=list)


def unit_values(
    observations: Sequence[Observation], method: str, unit: str
) -> dict[Hashable, float]:
    """Mean value of ``method`` per independent unit."""
    return _unit_means([item for item in observations if item.method == method], unit)


def _unit_means(observations: Sequence[Observation], unit: str) -> dict[Hashable, float]:
    groups: dict[Hashable, list[float]] = {}
    for item in observations:
        key = item.recording if unit == "recording" else (item.recording, item.seed)
        groups.setdefault(key, []).append(item.value)
    return {key: float(np.mean(values)) for key, values in groups.items()}


def analysis_unit(observations: Sequence[Observation]) -> str:
    """``recording`` when there are at least two recordings, otherwise ``seed``."""
    return "recording" if len({item.recording for item in observations}) > 1 else "seed"


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm step-down adjusted p-values, in the original order."""
    p = np.asarray(p_values, dtype=np.float64)
    order = np.argsort(p)
    adjusted = np.maximum.accumulate((p.size - np.arange(p.size)) * p[order])
    result = np.empty(p.size)
    result[order] = np.minimum(adjusted, 1.0)
    return result.tolist()


def compare_to_baseline(
    observations: Sequence[Observation], baseline: str, confidence: float = 0.95
) -> list[PairedComparison]:
    """Paired comparison of every other method with ``baseline``.

    Both the paired t-test and the Wilcoxon signed-rank test are reported, with a Shapiro-Wilk
    check of the differences, so the reader can judge which assumptions hold. P-values are also
    given after Holm correction over the methods compared.
    """
    methods = list(dict.fromkeys(item.method for item in observations))
    if baseline not in methods:
        raise InvalidParameterError(f"The baseline '{baseline}' has no results.")
    unit = analysis_unit(observations)
    own = {item.input: item for item in observations if item.method == baseline}
    results: list[PairedComparison] = []
    for method in methods:
        if method == baseline:
            continue
        pairs = [(item, own[item.input]) for item in observations
                 if item.method == method and item.input in own]
        if not pairs:
            continue
        differences = [
            Observation(new.recording, new.seed, method, new.value - old.value, new.segment)
            for new, old in pairs
        ]
        per_unit = np.array(list(_unit_means(differences, unit).values()))
        results.append(_paired(per_unit, method, baseline, unit, confidence))
        everything = {item.input for item in observations if item.method == method} | set(own)
        unmatched = len(everything) - len(pairs)
        if unmatched:
            results[-1].notes.append(
                f"Runs left out because one of the methods has no result there: {unmatched}."
            )
    correct([results])
    return results


def correct(families: Sequence[Sequence[PairedComparison]]) -> None:
    """Holm correction in place. Every item of ``families`` is one family of tests."""
    for family in families:
        for source, target in (("t_test_p", "t_test_p_holm"),
                               ("wilcoxon_p", "wilcoxon_p_holm")):
            available = [item for item in family if getattr(item, source) is not None]
            if available:
                adjusted = holm([getattr(item, source) for item in available])
                for item, value in zip(available, adjusted, strict=True):
                    setattr(item, target, value)


def _paired(
    d: np.ndarray, method: str, baseline: str, unit: str, confidence: float
) -> PairedComparison:
    summary = summarise(d.tolist(), confidence)
    notes: list[str] = []
    if unit == "seed":
        notes.append(
            "Only one independent recording is included. The test covers noise realisations on "
            "that recording and does not generalise to other recordings or people."
        )
    result = PairedComparison(
        method, baseline, unit, int(d.size), summary.mean, summary.ci_low, summary.ci_high,
        None, None, None, None, notes=notes,
    )
    if d.size < 2:
        notes.append("A paired test needs at least two units.")
        return result
    assert summary.sd is not None
    # Differences equal up to rounding have no meaningful variance.
    if summary.sd <= 1e-12 * max(1e-300, float(np.max(np.abs(d)))) or not np.any(d):
        notes.append("The differences do not vary, so no test statistic is defined.")
        return result
    result.effect_size_dz = summary.mean / summary.sd
    result.t_test_p = float(stats.ttest_1samp(d, 0.0).pvalue)
    result.wilcoxon_p = float(stats.wilcoxon(d).pvalue)
    if d.size >= 3:
        result.shapiro_p = float(stats.shapiro(d).pvalue)
        if result.shapiro_p < 0.05:
            notes.append(
                "The differences depart from normality (Shapiro-Wilk p < 0.05). Prefer the "
                "Wilcoxon result."
            )
    if d.size < 6:
        notes.append(
            f"With {d.size} units the two-sided Wilcoxon test cannot reach p < 0.05."
        )
    if d.size < 10:
        notes.append("The sample is too small for the normality check to be informative.")
    return result
