"""Exception hierarchy.

Every error the engine raises on purpose derives from :class:`EngineError` and carries
a stable ``code``. The message is written for the researcher: it states what was
wrong and, where possible, what would be valid.
"""

from __future__ import annotations


class EngineError(ValueError):
    """Base class for all anticipated engine failures."""

    code = "engine_error"


class InvalidParameterError(EngineError):
    """An algorithm parameter is outside its valid domain."""

    code = "invalid_parameter"


class InvalidSignalError(EngineError):
    """A signal is empty, non-finite, too short or has the wrong shape."""

    code = "invalid_signal"


class SamplingError(EngineError):
    """The sampling frequency is missing, contradictory or not uniform."""

    code = "sampling_error"


class DataImportError(EngineError):
    """A file could not be interpreted as a recording."""

    code = "data_import_error"


class MissingReferenceError(EngineError):
    """An operation needs a reference signal that does not exist."""

    code = "missing_reference"


class NumericalInstabilityError(EngineError):
    """A filter design is unstable, a recursion diverged or a result is lost in rounding."""

    code = "numerical_instability"


class UnknownComponentError(EngineError):
    """A requested algorithm, noise model or metric is not registered."""

    code = "unknown_component"
