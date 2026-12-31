"""Reproducible experiments: configuration, execution and environment capture."""

from .attribution import attribute_error
from .config import (
    CLEAN_LABEL,
    MAX_RUNS,
    ExperimentConfig,
    MethodConfig,
    RecordingSelection,
    StepConfig,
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
    "CLEAN_LABEL", "MAX_RUNS", "ChainResult", "Condition", "ExperimentConfig", "MethodConfig",
    "RecordingProvider", "RecordingSelection", "RunResult", "RunSpec", "StepConfig",
    "attribute_error", "build_condition", "environment", "evaluate_signal", "execute_run", "expand",
    "noisy_recording", "process_and_evaluate", "processed_recording", "run_chain", "run_experiment",
    "source_digest",
]
