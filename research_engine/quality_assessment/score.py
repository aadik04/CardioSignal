r"""A combined score whose construction is open to inspection.

Every component maps one indicator linearly to a quality between 0 and 1,

.. math:: q_i = \min\Bigl(1, \max\Bigl(0,\ \frac{v_i - p_i}{g_i - p_i}\Bigr)\Bigr),

where :math:`g_i` is the value that counts as good and :math:`p_i` the one that counts as poor.
The score is their weighted mean, :math:`\sum w_i q_i / \sum w_i`, or the lowest :math:`q_i`.

The score is a heuristic for sorting windows of similar recordings. It is not a validated index,
and it says nothing about the health of a person.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .features import FEATURES, QualityWindow


class ScoreComponent(BaseModel):
    """How one indicator enters the score."""

    model_config = ConfigDict(extra="forbid")

    feature: str
    #: Value that counts as 1, and value that counts as 0. Either may be the larger one.
    good: float = Field(allow_inf_nan=False)
    poor: float = Field(allow_inf_nan=False)
    weight: float = Field(default=1.0, gt=0, le=1000, allow_inf_nan=False)

    @field_validator("feature")
    @classmethod
    def _usable(cls, value: str) -> str:
        if value not in FEATURES:
            raise ValueError(f"unknown quality indicator '{value}'")
        if value == "snr_db":
            raise ValueError("the true SNR needs the clean signal and cannot be part of a score")
        return value

    @model_validator(mode="after")
    def _distinct(self) -> ScoreComponent:
        if self.good == self.poor:
            raise ValueError("the good and the poor value of a component must differ")
        return self

    def quality(self, value: float) -> float:
        return min(1.0, max(0.0, (value - self.poor) / (self.good - self.poor)))


def _default_components() -> list[ScoreComponent]:
    """1 at the median and 0 at the 99th percentile of the development recordings, rounded.

    ``experiments/scripts/measure_indicators.py`` prints these percentiles. Flat and clipped
    samples hardly occur there, so their poor values are the limits of the quality-aware strategy.
    The weights are equal, because nothing is known that would justify others.
    """
    return [
        ScoreComponent(feature="baseline_ratio", good=0.19, poor=1.8),
        ScoreComponent(feature="step_ratio", good=0.51, poor=2.4),
        ScoreComponent(feature="mains_ratio", good=0.0004, poor=0.007),
        ScoreComponent(feature="broadband_ratio", good=0.0029, poor=0.019),
        ScoreComponent(feature="flat_fraction", good=0.0, poor=0.1),
        ScoreComponent(feature="clipped_fraction", good=0.0, poor=0.01),
    ]


class ScoreConfig(BaseModel):
    """Complete definition of a score."""

    model_config = ConfigDict(extra="forbid")

    components: list[ScoreComponent] = Field(default_factory=_default_components, min_length=1,
                                             max_length=len(FEATURES))
    #: ``mean`` lets good properties outweigh poor ones. ``lowest`` does not.
    combine: Literal["mean", "lowest"] = "mean"

    @field_validator("components")
    @classmethod
    def _unique(cls, value: list[ScoreComponent]) -> list[ScoreComponent]:
        if len({item.feature for item in value}) != len(value):
            raise ValueError("an indicator can enter the score only once")
        return value


@dataclass(frozen=True)
class WindowScore:
    """Score of one window with everything it was made of."""

    #: ``None`` if an indicator is unavailable. Leaving it out would change the meaning.
    value: float | None
    #: Quality of every component between 0 and 1.
    qualities: dict[str, float | None]
    #: Component with the lowest quality.
    weakest: str | None
    missing: tuple[str, ...]


def score_windows(windows: Sequence[QualityWindow], config: ScoreConfig) -> list[WindowScore]:
    """Score every window. The components stay visible in the result."""
    total = sum(item.weight for item in config.components)
    scores = []
    for window in windows:
        qualities: dict[str, float | None] = {}
        for item in config.components:
            value = window.features[item.feature]
            qualities[item.feature] = None if value is None else item.quality(value)
        known = {name: value for name, value in qualities.items() if value is not None}
        missing = tuple(name for name in qualities if name not in known)
        weakest = min(known, key=known.__getitem__) if known else None
        result: float | None = None
        if not missing:
            assert weakest is not None
            result = known[weakest] if config.combine == "lowest" else sum(
                item.weight * known[item.feature] for item in config.components) / total
        scores.append(WindowScore(result, qualities, weakest, missing))
    return scores
