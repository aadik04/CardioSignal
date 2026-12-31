"""Declarative parameter specifications.

Algorithms and noise models describe their parameters with :class:`ParameterSpec`.
The same description drives validation here, the JSON published by the API, and the
forms the user interface renders, so the three can never disagree.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Literal

from .errors import InvalidParameterError

ParameterKind = Literal["float", "int", "choice", "bool"]


@dataclass(frozen=True)
class ParameterSpec:
    """Description of a single scalar parameter.

    ``minimum`` and ``maximum`` are inclusive unless the matching ``exclusive_*`` flag
    is set. ``visible_when`` maps another parameter name to the values for which this
    one is meaningful; it affects presentation only, never validation.
    """

    name: str
    label: str
    kind: ParameterKind
    default: Any
    description: str
    unit: str = ""
    minimum: float | None = None
    maximum: float | None = None
    exclusive_minimum: bool = False
    exclusive_maximum: bool = False
    choices: tuple[str, ...] = ()
    nullable: bool = False
    visible_when: Mapping[str, tuple[Any, ...]] = field(default_factory=dict)
    #: Heading under which the interface shows the parameter. Empty for the main ones.
    group: str = ""

    def validate(self, value: Any) -> Any:
        """Return ``value`` coerced to the declared kind or raise."""
        if value is None:
            if self.nullable:
                return None
            raise InvalidParameterError(f"Parameter '{self.name}' requires a value.")
        if self.kind == "bool":
            if not isinstance(value, bool):
                raise InvalidParameterError(f"Parameter '{self.name}' must be true or false.")
            return value
        if self.kind == "choice":
            if value not in self.choices:
                allowed = ", ".join(self.choices)
                raise InvalidParameterError(
                    f"Parameter '{self.name}' is {value!r}; valid choices are: {allowed}."
                )
            return value
        return self._validate_number(value)

    def _validate_number(self, value: Any) -> float | int:
        # bool is a subclass of int; accepting True as 1 would hide mistakes.
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise InvalidParameterError(f"Parameter '{self.name}' must be a number.")
        try:
            number = float(value)
        except OverflowError:  # an integer beyond the range of double precision
            number = math.inf
        if not math.isfinite(number):
            raise InvalidParameterError(f"Parameter '{self.name}' must be finite.")
        if self.kind == "int" and not number.is_integer():
            raise InvalidParameterError(f"Parameter '{self.name}' must be a whole number.")
        unit = f" {self.unit}" if self.unit else ""
        if self.minimum is not None:
            too_low = number <= self.minimum if self.exclusive_minimum else number < self.minimum
            if too_low:
                relation = "greater than" if self.exclusive_minimum else "at least"
                raise InvalidParameterError(
                    f"Parameter '{self.name}' is {number:g}{unit}; "
                    f"it must be {relation} {self.minimum:g}{unit}."
                )
        if self.maximum is not None:
            too_high = number >= self.maximum if self.exclusive_maximum else number > self.maximum
            if too_high:
                relation = "less than" if self.exclusive_maximum else "at most"
                raise InvalidParameterError(
                    f"Parameter '{self.name}' is {number:g}{unit}; "
                    f"it must be {relation} {self.maximum:g}{unit}."
                )
        return int(number) if self.kind == "int" else number

    def to_dict(self) -> dict[str, Any]:
        """JSON-serialisable description, consumed by the API and the UI."""
        return {
            "name": self.name,
            "label": self.label,
            "kind": self.kind,
            "default": self.default,
            "description": self.description,
            "unit": self.unit,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "exclusive_minimum": self.exclusive_minimum,
            "exclusive_maximum": self.exclusive_maximum,
            "choices": list(self.choices),
            "nullable": self.nullable,
            "visible_when": {key: list(values) for key, values in self.visible_when.items()},
            "group": self.group,
        }


def resolve_parameters(
    specs: Iterable[ParameterSpec], supplied: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Merge ``supplied`` over the defaults and validate every value.

    Unknown names are rejected: a misspelt parameter must never be ignored, because the
    run would silently use a default the researcher did not intend.
    """
    by_name = {spec.name: spec for spec in specs}
    supplied = dict(supplied or {})
    unknown = sorted(set(supplied) - set(by_name))
    if unknown:
        known = ", ".join(sorted(by_name)) or "none"
        raise InvalidParameterError(
            f"Unknown parameters: {', '.join(unknown)}. Known parameters: {known}."
        )
    return {
        name: spec.validate(supplied.get(name, spec.default)) for name, spec in by_name.items()
    }
