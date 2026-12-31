"""Shared contracts: errors, parameters, signals and the algorithm interface."""

from .algorithm import (
    ALGORITHMS,
    Algorithm,
    AlgorithmDoc,
    AlgorithmRegistry,
    DesignFacts,
    FrequencyMark,
    ProcessingClass,
    ProcessingResult,
)
from .errors import (
    DataImportError,
    EngineError,
    InvalidParameterError,
    InvalidSignalError,
    MissingReferenceError,
    NumericalInstabilityError,
    SamplingError,
    UnknownComponentError,
)
from .parameters import ParameterSpec, resolve_parameters
from .signal import (
    BEAT_SYMBOLS,
    NORMAL_BEAT_SYMBOLS,
    Annotations,
    FloatArray,
    GroundTruth,
    IntArray,
    Origin,
    Recording,
    array_digest,
    as_signal,
    check_sampling_frequency,
    is_constant,
    is_rounding_error,
    segment_bounds,
)
from .text import count

__all__ = [
    "ALGORITHMS", "BEAT_SYMBOLS", "Algorithm", "AlgorithmDoc", "AlgorithmRegistry",
    "Annotations", "DataImportError", "DesignFacts", "EngineError", "FloatArray", "FrequencyMark",
    "GroundTruth", "IntArray",
    "InvalidParameterError", "InvalidSignalError", "MissingReferenceError",
    "NORMAL_BEAT_SYMBOLS", "NumericalInstabilityError", "Origin", "ParameterSpec",
    "ProcessingClass", "ProcessingResult", "Recording", "SamplingError", "UnknownComponentError",
    "array_digest", "as_signal", "check_sampling_frequency", "count", "is_constant",
    "is_rounding_error", "resolve_parameters", "segment_bounds",
]
