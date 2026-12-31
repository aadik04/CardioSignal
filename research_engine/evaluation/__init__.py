"""Quantitative evaluation."""

from .metrics import METRICS, TIMING, MetricSpec, error_part_metrics, estimate_lag, waveform_metrics
from .morphology import AverageBeat, average_beat, compare_average_beats
from .qrs import QrsComparison, compare_beats, detect_qrs, match_beats
from .report import (
    EVIDENCE_CATEGORIES,
    REFERENCE_EXPLANATIONS,
    EvaluationConfig,
    EvaluationReport,
    ReferenceKind,
    evaluate,
    evaluation_window,
    evidence_category,
)
from .spectral import (
    Spectrogram,
    Spectrum,
    amplitude_spectrum,
    band_power,
    mean_coherence,
    power_spectral_density,
    spectrogram,
)
from .statistics import Observation, PairedComparison, Summary, compare_to_baseline, summarise

__all__ = [
    "EVIDENCE_CATEGORIES", "METRICS", "REFERENCE_EXPLANATIONS", "TIMING", "AverageBeat",
    "EvaluationConfig", "EvaluationReport", "MetricSpec", "Observation", "PairedComparison",
    "QrsComparison", "ReferenceKind", "Spectrogram", "Spectrum", "Summary", "amplitude_spectrum",
    "average_beat", "band_power", "compare_average_beats", "compare_beats", "compare_to_baseline",
    "detect_qrs", "error_part_metrics", "estimate_lag", "evaluate", "evaluation_window",
    "evidence_category", "match_beats", "mean_coherence", "power_spectral_density", "spectrogram",
    "summarise", "waveform_metrics",
]
