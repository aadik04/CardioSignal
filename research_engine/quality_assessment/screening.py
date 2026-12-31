"""How well do reference-free indicators identify windows that are truly noisy?

This is the experimental interface for quality classification. The label is not an opinion: a
window counts as "low quality" when its true SNR, known only in controlled experiments, is below
a level chosen by the researcher.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy import stats
from sklearn.metrics import roc_auc_score

from ..core import InvalidParameterError
from .features import FEATURES, QualityWindow
from .score import WindowScore

SCREENING_CAUTIONS = (
    "Windows from one recording are not independent, and overlapping windows share samples.",
    "The AUC is computed on the same data that is being inspected. Confirm any chosen feature "
    "and threshold on recordings that were not used to choose them.",
    "Low quality here means low SNR against a known reference. It is not a clinical judgement.",
)


@dataclass
class FeatureScreening:
    feature: str
    n_windows: int
    n_low_quality: int
    #: Probability that a random low-SNR window ranks above a random high-SNR one, after the
    #: direction below has been applied. 0.5 is chance.
    auc: float | None
    #: ``high`` if larger values indicate low quality, ``low`` if smaller ones do, ``None`` if
    #: the feature does not separate the windows at all.
    direction: str | None
    spearman_with_snr: float | None


def _true_snr(windows: Sequence[QualityWindow]) -> list[float | None]:
    """Known SNR of every window; infinite where no noise was added.

    It is ``None`` where the reference is constant and has no power. Such windows are left out.
    """
    known = [math.inf if window.noise_free else window.features["snr_db"] for window in windows]
    if all(snr is None for snr in known):
        raise InvalidParameterError(
            "This analysis needs the true SNR of every window, hence a clean reference. Use a "
            "synthetic signal or a controlled experiment with added noise."
        )
    return known


def screen_features(
    windows: list[QualityWindow], snr_threshold_db: float
) -> list[FeatureScreening]:
    """Rank every proxy by its ability to separate windows below and above an SNR."""
    results = [
        _screen(name, [window.features[name] for window in windows], windows, snr_threshold_db)
        for name in FEATURES if name != "snr_db"
    ]
    return sorted(results, key=lambda item: -(item.auc if item.auc is not None else -1.0))


def screen_score(
    windows: list[QualityWindow], scores: Sequence[WindowScore], snr_threshold_db: float
) -> FeatureScreening:
    """The same test for a combined score, so that it can be compared with single indicators."""
    return _screen("score", [score.value for score in scores], windows, snr_threshold_db)


def _screen(
    name: str, raw: Sequence[float | None], windows: list[QualityWindow], snr_threshold_db: float
) -> FeatureScreening:
    known = _true_snr(windows)
    snr = np.array([np.nan if value is None else value for value in known], dtype=np.float64)
    low = snr < snr_threshold_db
    valid = np.array([value is not None and truth is not None
                      for value, truth in zip(raw, known, strict=True)])
    values = np.array([np.nan if value is None else value for value in raw], dtype=np.float64)
    v, labels, s = values[valid], low[valid], snr[valid]
    auc = direction = rho = None
    if v.size and labels.any() and not labels.all():
        auc = float(roc_auc_score(labels, v))
        if auc != 0.5:
            direction = "high" if auc > 0.5 else "low"
        auc = max(auc, 1.0 - auc)
    if v.size > 2 and np.unique(v).size > 1 and np.unique(s).size > 1:
        rho = float(stats.spearmanr(v, s).statistic)
    return FeatureScreening(name, int(v.size), int(np.count_nonzero(labels)), auc, direction, rho)


def confusion(
    windows: list[QualityWindow], flags: list[bool | None], snr_threshold_db: float
) -> dict[str, Any]:
    """Agreement between rule-based flags and the SNR label. Undecided windows are counted.

    A window whose true SNR is undefined has no label, so it counts as undecided too.
    """
    table = {"true_flag": 0, "false_flag": 0, "missed": 0, "correct_pass": 0, "undecided": 0}
    for snr, flag in zip(_true_snr(windows), flags, strict=True):
        low = snr is not None and snr < snr_threshold_db
        if flag is None or snr is None:
            table["undecided"] += 1
        elif flag:
            table["true_flag" if low else "false_flag"] += 1
        else:
            table["missed" if low else "correct_pass"] += 1
    positives = table["true_flag"] + table["missed"]
    negatives = table["false_flag"] + table["correct_pass"]
    return table | {
        "sensitivity": table["true_flag"] / positives if positives else None,
        "specificity": table["correct_pass"] / negatives if negatives else None,
    }
