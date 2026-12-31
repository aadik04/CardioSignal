"""Quantitative evaluation."""

from .metrics import METRICS, MetricSpec, estimate_lag, waveform_metrics
from .qrs import QrsComparison, compare_beats, detect_qrs, match_beats
from .report import (
    REFERENCE_EXPLANATIONS,
    EvaluationConfig,
    EvaluationReport,
    ReferenceKind,
    evaluate,
    evaluation_window,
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
    "METRICS", "REFERENCE_EXPLANATIONS", "EvaluationConfig", "EvaluationReport", "MetricSpec",
    "Observation", "PairedComparison", "QrsComparison", "ReferenceKind", "Spectrogram",
    "Spectrum", "Summary", "amplitude_spectrum", "band_power", "compare_beats",
    "compare_to_baseline", "detect_qrs", "estimate_lag", "evaluate", "evaluation_window",
    "match_beats", "mean_coherence", "power_spectral_density", "spectrogram", "summarise",
    "waveform_metrics",
]
