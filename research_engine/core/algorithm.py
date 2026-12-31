"""The contract every processing algorithm implements, and the registry that holds them."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar, Literal

import numpy as np
from numpy.typing import NDArray

from .errors import MissingReferenceError, NumericalInstabilityError, UnknownComponentError
from .parameters import ParameterSpec, resolve_parameters
from .signal import FloatArray, as_signal, check_sampling_frequency

#: ``causal``             each output sample depends on present and past input only.
#: ``offline_zero_phase`` forward-backward or delay-compensated; needs future samples.
#: ``offline_block``      transforms the whole segment at once, e.g. wavelets.
ProcessingClass = Literal["causal", "offline_zero_phase", "offline_block"]


@dataclass(frozen=True)
class AlgorithmDoc:
    """Technical documentation carried by the algorithm itself."""

    principle: str
    formula: str
    inputs: str
    assumptions: tuple[str, ...]
    limitations: tuple[str, ...]
    implementation: str
    references: tuple[str, ...] = ()
    #: Further properties as heading and text, e.g. convergence and stability.
    properties: tuple[tuple[str, str], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "principle": self.principle,
            "formula": self.formula,
            "inputs": self.inputs,
            "assumptions": list(self.assumptions),
            "limitations": list(self.limitations),
            "implementation": self.implementation,
            "references": list(self.references),
            "properties": [{"label": label, "text": text} for label, text in self.properties],
        }


@dataclass
class ProcessingResult:
    """Output of one algorithm together with everything needed to interpret it."""

    output: FloatArray
    processing_class: ProcessingClass
    parameters: dict[str, Any] = field(default_factory=dict)
    diagnostics: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    traces: dict[str, FloatArray] = field(default_factory=dict)
    #: Known constant delay of a causal linear-phase filter; ``None`` when not constant.
    delay_samples: float | None = None
    #: Samples until the start-up transient has decayed to 0.1 %.
    transient_samples: int = 0
    elapsed_s: float = 0.0


@dataclass(frozen=True)
class FrequencyMark:
    """A frequency that the design refers to, and what holds there."""

    frequency_hz: float
    kind: Literal["cutoff", "notch"]
    meaning: str
    #: Gain that the design prescribes there, with the passes of the chosen mode. ``None`` if the
    #: design does not fix it.
    level_db: float | None = None


@dataclass(frozen=True)
class DesignFacts:
    """What a linear filter was designed to be. Measured properties are computed separately."""

    #: Order of one pass as realised: number of poles, or of taps minus one.
    order: int
    order_explanation: str
    #: 2 if the signal passes forward and backward, which squares the magnitude.
    passes: int
    marks: tuple[FrequencyMark, ...] = ()
    #: Further limits that the design promises, as label and value.
    promises: tuple[tuple[str, str], ...] = ()


class Algorithm(ABC):
    """Base class for denoising algorithms.

    Subclasses define the class attributes and implement :meth:`_apply`. The public
    :meth:`process` validates inputs, copies them, times the call and checks the output,
    so an individual algorithm only contains its own mathematics.
    """

    id: ClassVar[str]
    name: ClassVar[str]
    category: ClassVar[str]
    version: ClassVar[str] = "1.0.0"
    parameters: ClassVar[tuple[ParameterSpec, ...]] = ()
    doc: ClassVar[AlgorithmDoc]
    requires_reference: ClassVar[bool] = False
    #: The algorithm can use a reference input but works without one.
    optional_reference: ClassVar[bool] = False
    minimum_length: ClassVar[int] = 16
    #: Whether the output is a linear function of the input, boundaries included. Only then can
    #: the remaining error be split exactly into distortion and the residue of each noise source.
    linear: ClassVar[bool] = False
    #: Components that replace this one. It stays available so that old experiments can be
    #: repeated, but it is not offered for new ones.
    superseded_by: ClassVar[tuple[str, ...]] = ()

    def resolve(self, params: Mapping[str, Any] | None) -> dict[str, Any]:
        """Merge ``params`` with the defaults and validate their individual ranges."""
        return resolve_parameters(self.parameters, params)

    def check(self, params: dict[str, Any], fs: float) -> None:  # noqa: B027  (optional hook)
        """Validate relations between parameters and ``fs``. Override where needed."""

    def process(
        self,
        x: Any,
        fs: float,
        params: Mapping[str, Any] | None = None,
        reference: Any | None = None,
    ) -> ProcessingResult:
        """Validate, run and verify the algorithm."""
        fs = check_sampling_frequency(fs)
        signal = as_signal(x, minimum_length=self.minimum_length)
        resolved = self.resolve(params)
        self.check(resolved, fs)
        ref: FloatArray | None = None
        if self.requires_reference or (self.optional_reference and reference is not None):
            if reference is None:
                raise MissingReferenceError(
                    f"{self.name} estimates interference from a separate reference input. "
                    "None was supplied, so no output can be computed. Configure a reference: a "
                    "synthesised mains sinusoid, a second recorded channel, a simulated "
                    "reference sensor (controlled experiments only) or a delayed copy of the "
                    "input (adaptive line enhancer)."
                )
            ref = as_signal(reference, name="reference")
            if ref.size != signal.size:
                raise MissingReferenceError(
                    f"The reference has {ref.size} samples but the signal has {signal.size}."
                )
        started = time.perf_counter()
        result = self._apply(signal, fs, resolved, ref)
        result.elapsed_s = time.perf_counter() - started
        result.parameters = resolved
        if result.output.shape != signal.shape:
            raise NumericalInstabilityError(
                f"{self.name} returned {result.output.shape}, expected {signal.shape}."
            )
        if not np.isfinite(result.output).all():
            raise NumericalInstabilityError(
                f"{self.name} produced non-finite values with these parameters."
            )
        return result

    @abstractmethod
    def _apply(
        self, x: FloatArray, fs: float, params: dict[str, Any], reference: FloatArray | None
    ) -> ProcessingResult:
        """Run the algorithm on validated input."""

    def frequency_response(
        self, params: Mapping[str, Any] | None, fs: float, frequencies: FloatArray
    ) -> NDArray[np.complex128] | None:
        """Effective complex response at ``frequencies`` in Hz.

        ``None`` means the algorithm is not linear and time-invariant, so no such response
        exists. It must never be replaced by an approximation presented as exact.
        """
        return None

    def group_delay(
        self, params: Mapping[str, Any] | None, fs: float, frequencies: FloatArray
    ) -> FloatArray | None:
        """Group delay in samples at ``frequencies``, or ``None`` if it is not defined.

        NaN marks a frequency that the filter removes completely, where delay has no meaning.
        """
        return None

    def design_facts(self, params: Mapping[str, Any] | None, fs: float) -> DesignFacts | None:
        """Order, cutoffs and promised limits of a filter with a frequency response."""
        return None

    def describe(self) -> dict[str, Any]:
        """JSON-serialisable description for the API."""
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "version": self.version,
            "requires_reference": self.requires_reference,
            "optional_reference": self.optional_reference,
            "linear": self.linear,
            "superseded_by": list(self.superseded_by),
            "parameters": [spec.to_dict() for spec in self.parameters],
            "documentation": self.doc.to_dict(),
        }


class AlgorithmRegistry:
    """Name-to-instance mapping. Registering an algorithm is all that is needed to use it."""

    def __init__(self) -> None:
        self._items: dict[str, Algorithm] = {}

    def register(self, algorithm_class: type[Algorithm]) -> type[Algorithm]:
        """Class decorator adding an algorithm to the registry."""
        instance = algorithm_class()
        if instance.id in self._items:
            raise ValueError(f"Algorithm id '{instance.id}' is already registered.")
        self._items[instance.id] = instance
        return algorithm_class

    def get(self, algorithm_id: str) -> Algorithm:
        try:
            return self._items[algorithm_id]
        except KeyError:
            known = ", ".join(sorted(self._items))
            raise UnknownComponentError(
                f"Unknown algorithm '{algorithm_id}'. Registered: {known}."
            ) from None

    def all(self) -> list[Algorithm]:
        return list(self._items.values())

    def unregister(self, algorithm_id: str) -> None:
        """Remove an algorithm. Intended for tests."""
        self._items.pop(algorithm_id, None)


ALGORITHMS = AlgorithmRegistry()
