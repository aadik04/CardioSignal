"""Heartbeat detection and comparison with reference annotations."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment
from wfdb import processing

from ..core import FloatArray, IntArray, InvalidParameterError

DETECTOR = "wfdb.processing.XQRS"
#: Match window of ANSI/AAMI EC57 for beat comparison.
DEFAULT_TOLERANCE_MS = 150.0
#: XQRS filters from 5 to 20 Hz, so the Nyquist frequency must lie above 20 Hz.
MINIMUM_FS = 40.0


def detect_qrs(x: FloatArray, fs: float) -> IntArray:
    """R peak samples found by WFDB's XQRS detector. Empty when nothing is found."""
    if fs <= MINIMUM_FS:
        raise InvalidParameterError(
            f"The beat detector needs a sampling frequency above {MINIMUM_FS:g} Hz, "
            f"and this signal has {fs:g} Hz."
        )
    # XQRS correlates candidates with a template and divides by zero where the signal is flat.
    # It treats the result as no match, which is right, so this is no reason for a warning.
    with np.errstate(divide="ignore", invalid="ignore"):
        found = processing.xqrs_detect(np.asarray(x, dtype=np.float64), fs, verbose=False)
    return np.unique(np.asarray(found, dtype=np.int64))


def match_beats(reference: IntArray, detected: IntArray, tolerance: int) -> list[tuple[int, int]]:
    """Optimal one-to-one matching of two sorted event lists, returned as index pairs.

    Among all assignments that pair events at most ``tolerance`` samples apart, the one with the
    most pairs is chosen, and among those the one with the smallest total distance. Each event is
    used at most once, so a double detection counts as one true and one false positive.
    """
    first = np.searchsorted(detected, reference - tolerance, side="left")
    last = np.searchsorted(detected, reference + tolerance, side="right")
    pairs: list[tuple[int, int]] = []
    i = 0
    while i < reference.size:
        # Collect reference beats whose candidate detections overlap; groups are independent.
        stop, reach = i + 1, int(last[i])
        while stop < reference.size and first[stop] < reach:
            reach = max(reach, int(last[stop]))
            stop += 1
        begin = int(first[i])
        if reach > begin:
            distance = np.abs(
                reference[i:stop, np.newaxis] - detected[np.newaxis, begin:reach]
            ).astype(np.float64)
            # A forbidden pair costs more than any set of allowed pairs in the group.
            forbidden = (tolerance + 1.0) * (min(distance.shape) + 1)
            cost = np.where(distance <= tolerance, distance, forbidden)
            rows, columns = linear_sum_assignment(cost)
            pairs.extend(
                (i + int(row), begin + int(column))
                for row, column in zip(rows, columns, strict=True)
                if distance[row, column] <= tolerance
            )
        i = stop
    return pairs


@dataclass(frozen=True)
class QrsComparison:
    """Beat-by-beat comparison. Ratios are ``None`` when their denominator is zero."""

    true_positives: int
    false_negatives: int
    false_positives: int
    sensitivity: float | None
    positive_predictive_value: float | None
    f1: float | None
    mean_timing_error_ms: float | None
    mean_absolute_timing_error_ms: float | None
    timing_error_sd_ms: float | None
    tolerance_ms: float


def compare_beats(
    reference: IntArray,
    detected: IntArray,
    fs: float,
    *,
    tolerance_ms: float = DEFAULT_TOLERANCE_MS,
    window: tuple[int, int] | None = None,
) -> QrsComparison:
    """Compare detections with reference beats.

    Matching uses all events. Only then are events outside ``window`` (half-open samples)
    dropped, so a beat close to the window edge is not penalised because its partner lies just
    beyond it. A timing error is detection minus reference: positive means late.
    """
    if not tolerance_ms > 0:
        raise InvalidParameterError("The match tolerance must be positive.")
    reference = np.unique(np.asarray(reference, dtype=np.int64))
    detected = np.unique(np.asarray(detected, dtype=np.int64))
    pairs = match_beats(reference, detected, int(tolerance_ms * 1e-3 * fs))
    lo, hi = window if window is not None else (-(2**62), 2**62)
    in_window = (reference >= lo) & (reference < hi)
    matched = [(i, j) for i, j in pairs if in_window[i]]
    tp = len(matched)
    fn = int(np.count_nonzero(in_window)) - tp
    unmatched = np.ones(detected.size, dtype=bool)
    unmatched[[j for _, j in pairs]] = False
    fp = int(np.count_nonzero(unmatched & (detected >= lo) & (detected < hi)))
    errors = np.array([detected[j] - reference[i] for i, j in matched]) * 1e3 / fs
    return QrsComparison(
        true_positives=tp,
        false_negatives=fn,
        false_positives=fp,
        sensitivity=tp / (tp + fn) if tp + fn else None,
        positive_predictive_value=tp / (tp + fp) if tp + fp else None,
        f1=2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
        mean_timing_error_ms=float(np.mean(errors)) if tp else None,
        mean_absolute_timing_error_ms=float(np.mean(np.abs(errors))) if tp else None,
        timing_error_sd_ms=float(np.std(errors, ddof=1)) if tp > 1 else None,
        tolerance_ms=tolerance_ms,
    )
