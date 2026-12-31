"""Reproducible experiments: configuration, execution and environment capture."""

from .analysis import (
    DETECTOR_ROW,
    INPUT_ROW,
    MetricAnalysis,
    analyse,
    available_metrics,
    comparison_rows,
    condition_info,
    summary_rows,
    without_values,
)
from .attribution import attribute_error
from .config import (
    CLEAN_LABEL,
    MAX_RUNS,
    ExperimentConfig,
    MethodConfig,
    RecordingSelection,
    StepConfig,
)
from .design import (
    MAX_STORED_BYTES,
    ContainedNoise,
    RecordingFacts,
    Remark,
    check_storage,
    contained_noise,
    expected_reference,
    facts_of,
    independent_source,
    resolve_design,
    review_design,
    settings_as_run,
    source_of,
    stored_bytes,
)
from .environment import environment, source_digest
from .noisy import noisy_recording
from .processed import processed_recording
from .runner import (
    ChainResult,
    Condition,
    RecordingProvider,
    RunResult,
    RunSpec,
    build_condition,
    evaluate_signal,
    execute_run,
    expand,
    process_and_evaluate,
    run_chain,
    run_experiment,
)

__all__ = [
    "CLEAN_LABEL", "DETECTOR_ROW", "INPUT_ROW", "MAX_RUNS", "MAX_STORED_BYTES", "ChainResult",
    "Condition", "ContainedNoise", "ExperimentConfig", "MethodConfig", "MetricAnalysis",
    "RecordingFacts", "RecordingProvider", "RecordingSelection", "Remark", "RunResult", "RunSpec",
    "StepConfig", "analyse", "attribute_error", "available_metrics", "build_condition",
    "check_storage", "comparison_rows", "condition_info", "contained_noise", "environment",
    "evaluate_signal", "execute_run", "expand", "expected_reference", "facts_of",
    "independent_source", "noisy_recording", "process_and_evaluate", "processed_recording",
    "resolve_design", "review_design", "run_chain", "run_experiment", "settings_as_run",
    "source_digest", "source_of", "stored_bytes", "summary_rows", "without_values",
]
