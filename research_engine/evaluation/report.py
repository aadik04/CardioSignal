"""Evaluation of one processed signal against whatever ground truth legitimately exists."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..core import FloatArray, IntArray, InvalidParameterError, Origin, UnknownComponentError
from .metrics import METRICS, DcMode, error_signal, waveform_metrics
from .morphology import SHAPE_METRICS, AverageBeat, compare_average_beats
from .qrs import DEFAULT_TOLERANCE_MS, MINIMUM_FS, compare_beats, detect_qrs
from .spectral import mean_coherence, power_spectral_density

#: What the reference is, which determines what a reconstruction error means.
ReferenceKind = Literal[
    "synthetic_clean", "original_before_added_noise", "paired_recording", "none"
]

REFERENCE_EXPLANATIONS: dict[str, str] = {
    "synthetic_clean": "The clean signal is known exactly because it was generated.",
    "original_before_added_noise":
        "The reference is the recording before noise was added. It may contain noise of its own, "
        "and removing that noise counts as error.",
    "paired_recording":
        "The reference is a separate recording declared to be the clean counterpart.",
    "none": "No clean reference exists. Reconstruction errors cannot be computed; only "
            "beat detection against annotations and proxy quality indicators are available.",
}

#: What a result can claim, by the kind of its reference. Results of different categories answer
#: different questions and are never averaged together.
EVIDENCE_CATEGORIES: dict[str, dict[str, Any]] = {
    "synthetic": {
        "number": 1, "name": "Synthetic signal with a known clean reference",
        "explanation": "The clean signal is known exactly. Results describe the methods on a "
                       "mathematical model, not on recorded ECGs."},
    "controlled": {
        "number": 2, "name": "Real recording with controlled added noise",
        "explanation": "The recording before the noise was added serves as computational "
                       "reference. It is not free of noise, so removing noise that it already "
                       "contained counts as error."},
    "no_reference": {
        "number": 3, "name": "Recording without a verified clean reference",
        "explanation": "No clean signal is known. Errors, SNR and wave shapes cannot be "
                       "computed. Only beat detection against annotations is available, which "
                       "judges detector and method together."},
}


def evidence_category(kind: ReferenceKind, origin: Origin = "measured") -> str:
    """Key into :data:`EVIDENCE_CATEGORIES` for a reference and the origin of the signal."""
    if origin == "synthetic" and kind != "none":
        return "synthetic"
    return {"synthetic_clean": "synthetic", "original_before_added_noise": "controlled",
            "paired_recording": "controlled", "none": "no_reference"}[kind]


QRS_HALF_WINDOW_S = 0.05
_PART_METRICS = ("noisy_part_rmse", "quiet_part_rmse")
SPECTRAL_BAND_HZ = (0.5, 40.0)
BANDS_HZ: tuple[tuple[str, float, float | None], ...] = (
    ("Baseline (0-0.5 Hz)", 0.0, 0.5),
    ("P and T waves (0.5-5 Hz)", 0.5, 5.0),
    ("QRS (5-15 Hz)", 5.0, 15.0),
    ("QRS detail (15-40 Hz)", 15.0, 40.0),
    ("Above 40 Hz", 40.0, None),
)


class EvaluationConfig(BaseModel):
    """Conventions applied identically to every method in a comparison."""

    model_config = ConfigDict(extra="forbid")

    dc_mode: DcMode = "remove_mean"
    #: Time removed from each end before any metric is computed.
    edge_exclusion_s: float = Field(default=1.0, ge=0, allow_inf_nan=False)
    metrics: list[str] | None = None
    qrs_tolerance_ms: float = Field(default=DEFAULT_TOLERANCE_MS, gt=0, le=500)

    @field_validator("metrics")
    @classmethod
    def _known(cls, value: list[str] | None) -> list[str] | None:
        if value is not None:
            if not value:
                raise ValueError("select at least one metric")
            unknown = sorted(set(value) - set(METRICS))
            if unknown:
                raise UnknownComponentError(f"Unknown metrics: {', '.join(unknown)}")
        return value


@dataclass
class EvaluationReport:
    #: Metric id to value. ``None`` means not computed; ``unavailable`` says why.
    values: dict[str, float | None]
    unavailable: dict[str, str]
    reference_kind: ReferenceKind
    window_s: tuple[float, float]
    beat_counts: dict[str, int] | None
    band_powers: list[dict[str, Any]]
    #: Average beat of the reference and of the signal under test, if they could be formed.
    average_beats: tuple[AverageBeat, AverageBeat] | None = None


def evaluation_window(n: int, fs: float, edge_exclusion_s: float) -> tuple[int, int]:
    """Half-open sample range left after dropping both edges. At least one second remains."""
    edge = round(edge_exclusion_s * fs)
    if n - 2 * edge < max(8, round(fs)):
        raise InvalidParameterError(
            f"Excluding {edge_exclusion_s:g} s at each end of a {n / fs:g} s segment leaves less "
            "than one second to evaluate."
        )
    return edge, n - edge


def evaluate(
    test: FloatArray,
    fs: float,
    *,
    reference: FloatArray | None,
    reference_kind: ReferenceKind,
    beats: IntArray | None,
    config: EvaluationConfig | None = None,
    normal_beats: IntArray | None = None,
    unprocessed: FloatArray | None = None,
    expected_lag: int = 0,
    noise_active: NDArray[np.bool_] | None = None,
) -> EvaluationReport:
    """Compute every requested metric that the available ground truth permits.

    ``normal_beats`` are averaged to measure single waves; other beats have another shape.
    ``unprocessed`` is the input of the method, against which an improvement is measured.
    ``expected_lag`` is the constant delay in samples that the method is known to have.
    ``noise_active`` marks the samples to which noise was added, if that is known.
    """
    config = config or EvaluationConfig()
    if (reference is None) != (reference_kind == "none"):
        raise InvalidParameterError("The reference signal and its declared kind disagree.")
    i0, i1 = evaluation_window(test.size, fs, config.edge_exclusion_s)
    values: dict[str, float | None] = {}
    unavailable: dict[str, str] = {}
    test_window = test[i0:i1]
    selected = list(config.metrics) if config.metrics is not None else list(METRICS)
    has_beats = beats is not None and bool(np.any((beats >= i0) & (beats < i1)))
    averages: tuple[AverageBeat, AverageBeat] | None = None

    def wanted(*names: str) -> bool:
        return any(name in selected for name in names)

    if reference is not None:
        ref_window = reference[i0:i1]
        values |= waveform_metrics(ref_window, test_window, fs, config.dc_mode, expected_lag)
        if values["snr_db"] is None:
            unavailable["snr_db"] = "The error is zero, so the SNR is infinite."
        if values["pearson_r"] is None:
            unavailable["pearson_r"] = "The output is constant, so correlation is undefined."
        _improvement(ref_window, test_window, unprocessed, (i0, i1), config, values, unavailable)
        _edge_error(reference, test, (i0, i1), config, values, unavailable)
        if wanted(*_PART_METRICS):
            _part_errors(ref_window, test_window, None if noise_active is None
                         else noise_active[i0:i1], config, values, unavailable)
        if wanted("log_spectral_distance_db", "coherence"):
            _spectral_metrics(ref_window, test_window, fs, values, unavailable)
        if has_beats and wanted("qrs_rmse", "non_qrs_rmse", "qrs_amplitude_error_percent"):
            assert beats is not None
            _qrs_shape_metrics(ref_window, test_window, fs, beats - i0, config, values)
        if has_beats and wanted(*SHAPE_METRICS):
            inside = None if normal_beats is None else (
                normal_beats[(normal_beats >= i0) & (normal_beats < i1)] - i0)
            lag_ms = values["lag_ms"]
            assert lag_ms is not None
            outcome = compare_average_beats(ref_window, test_window, fs, inside,
                                            round(lag_ms * fs / 1e3))
            if isinstance(outcome, str):
                unavailable |= dict.fromkeys(SHAPE_METRICS, outcome)
            else:
                values |= outcome.values
                unavailable |= outcome.unavailable
                averages = outcome.reference, outcome.test

    counts: dict[str, int] | None = None
    detection = ("qrs_sensitivity", "qrs_ppv", "qrs_f1", "qrs_timing_mae_ms",
                 "qrs_timing_bias_ms")
    if has_beats and fs <= MINIMUM_FS:
        unavailable |= dict.fromkeys(
            detection, f"The beat detector needs a sampling frequency above {MINIMUM_FS:g} Hz.")
    elif has_beats and wanted(*detection):
        assert beats is not None
        comparison = compare_beats(beats, detect_qrs(test, fs), fs,
                                   tolerance_ms=config.qrs_tolerance_ms, window=(i0, i1))
        counts = {
            "true_positives": comparison.true_positives,
            "false_negatives": comparison.false_negatives,
            "false_positives": comparison.false_positives,
        }
        values |= {
            "qrs_sensitivity": comparison.sensitivity,
            "qrs_ppv": comparison.positive_predictive_value,
            "qrs_f1": comparison.f1,
            "qrs_timing_mae_ms": comparison.mean_absolute_timing_error_ms,
            "qrs_timing_bias_ms": comparison.mean_timing_error_ms,
        }
        for name in ("qrs_ppv", "qrs_timing_mae_ms", "qrs_timing_bias_ms"):
            if values[name] is None:
                unavailable[name] = "No beat was detected."

    result: dict[str, float | None] = {}
    reasons: dict[str, str] = {}
    for name in selected:
        value = values.get(name)
        result[name] = value
        if value is None:
            reasons[name] = unavailable.get(name) or _missing_reason(
                name, reference is not None, has_beats
            )
    bands = band_table(test_window, reference[i0:i1] if reference is not None else None, fs)
    return EvaluationReport(result, reasons, reference_kind, (i0 / fs, i1 / fs), counts, bands,
                            averages)


def _missing_reason(name: str, has_reference: bool, has_beats: bool) -> str:
    needs = METRICS[name].requires
    if "reference" in needs and not has_reference:
        return "Requires a clean reference signal, which does not exist for this recording."
    if "beats" in needs and not has_beats:
        return "Requires beat annotations inside the evaluation window."
    return "Undefined for this signal."


def _improvement(reference, test, unprocessed, window, config, values, unavailable) -> None:
    """Difference of two SNR values. The common signal power cancels."""
    if unprocessed is None:
        return
    before = error_signal(reference, unprocessed[slice(*window)], config.dc_mode)
    after = error_signal(reference, test, config.dc_mode)
    power_before, power_after = float(np.sum(before**2)), float(np.sum(after**2))
    if power_before == 0:
        unavailable["snr_improvement_db"] = (
            "The input has no error, so nothing can be improved. Look at the RMSE, which is pure "
            "distortion here.")
    elif power_after == 0:
        unavailable["snr_improvement_db"] = "The error is zero, so the SNR is infinite."
    else:
        values["snr_improvement_db"] = 10 * float(np.log10(power_before / power_after))


def _edge_error(reference, test, window, config, values, unavailable) -> None:
    """Error in the excluded ends, with the offset convention of the evaluation window."""
    i0, i1 = window
    if i0 == 0:
        unavailable["edge_rmse"] = "No time at the ends is excluded from the other metrics."
        return
    offset = 0.0
    if config.dc_mode == "remove_mean":
        offset = float(np.mean(reference[i0:i1]) - np.mean(test[i0:i1]))
    error = np.concatenate([reference[:i0] - test[:i0], reference[i1:] - test[i1:]]) - offset
    values["edge_rmse"] = float(np.sqrt(np.mean(error**2)))


def _part_errors(reference, test, active, config, values, unavailable) -> None:
    """Error with and without added noise, both relative to the offset of the whole window."""
    if active is None or active.all() or not active.any():
        reason = ("The added noise fills the whole evaluation window."
                  if active is not None and active.all() else
                  "No noise was added in the evaluation window.")
        unavailable |= dict.fromkeys(_PART_METRICS, reason)
        return
    error = error_signal(reference, test, config.dc_mode)
    values["noisy_part_rmse"] = float(np.sqrt(np.mean(error[active] ** 2)))
    values["quiet_part_rmse"] = float(np.sqrt(np.mean(error[~active] ** 2)))


def _spectral_metrics(reference, test, fs, values, unavailable) -> None:
    low, high = SPECTRAL_BAND_HZ
    high = min(high, 0.95 * fs / 2)
    a, b = power_spectral_density(reference, fs), power_spectral_density(test, fs)
    mask = (a.frequencies >= low) & (a.frequencies <= high)
    if np.any(a.values[mask] <= 0) or np.any(b.values[mask] <= 0) or not mask.any():
        values["log_spectral_distance_db"] = None
        unavailable["log_spectral_distance_db"] = "A spectrum has zero power inside the band."
    else:
        difference = 10 * np.log10(a.values[mask] / b.values[mask])
        values["log_spectral_distance_db"] = float(np.sqrt(np.mean(difference**2)))
    values["coherence"] = mean_coherence(reference, test, fs, low, high)
    if values["coherence"] is None:
        unavailable["coherence"] = "Needs at least 5 s of signal to average over segments."


def _qrs_shape_metrics(reference, test, fs, beats, config, values) -> None:
    half = round(QRS_HALF_WINDOW_S * fs)
    inside = np.zeros(reference.size, dtype=bool)
    for beat in beats:
        inside[max(0, beat - half) : max(0, beat + half + 1)] = True
    error = error_signal(reference, test, config.dc_mode)
    if inside.any():
        values["qrs_rmse"] = float(np.sqrt(np.mean(error[inside] ** 2)))
    if not inside.all():
        values["non_qrs_rmse"] = float(np.sqrt(np.mean(error[~inside] ** 2)))
    ratios = []
    for beat in beats:
        if beat - half < 0 or beat + half >= reference.size:
            continue
        span = np.ptp(reference[beat - half : beat + half + 1])
        if span > 0:
            ratios.append(np.ptp(test[beat - half : beat + half + 1]) / span)
    if ratios:
        values["qrs_amplitude_error_percent"] = float(100 * (np.median(ratios) - 1))


def band_table(
    test: FloatArray, reference: FloatArray | None, fs: float
) -> list[dict[str, Any]]:
    """Power per physiological band, for the test signal and the reference if there is one."""
    spectrum = power_spectral_density(test, fs)
    reference_spectrum = power_spectral_density(reference, fs) if reference is not None else None

    def total(source, low, high):
        f = source.frequencies
        mask = (f >= low) if high is None else (f >= low) & (f < high)
        return float(np.sum(source.values[mask]) * (f[1] - f[0]))

    return [
        {
            "band": label,
            "test_power": total(spectrum, low, high),
            "reference_power":
                total(reference_spectrum, low, high) if reference_spectrum is not None else None,
        }
        for label, low, high in BANDS_HZ
        if low < fs / 2
    ]
