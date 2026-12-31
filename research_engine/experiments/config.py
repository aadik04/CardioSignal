"""Declarative experiment definitions. A configuration fully determines the numerical result."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..adaptive import ReferenceConfig
from ..evaluation import METRICS, EvaluationConfig
from ..noise_models import NoiseConfig
from ..preprocessing import MissingPolicy

MAX_RUNS = 5000


class StepConfig(BaseModel):
    """One algorithm in a processing chain."""

    model_config = ConfigDict(extra="forbid")

    algorithm: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    reference: ReferenceConfig | None = None


class MethodConfig(BaseModel):
    """A labelled processing chain; steps are applied in order."""

    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=120)
    steps: list[StepConfig] = Field(min_length=1, max_length=8)


class RecordingSelection(BaseModel):
    """A channel and time interval of a recording."""

    model_config = ConfigDict(extra="forbid")

    recording_id: str = Field(min_length=1)
    channel: int = Field(default=0, ge=0)
    start_s: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    end_s: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    missing_policy: MissingPolicy = "reject"
    #: Recording declared to be the clean counterpart of this one, sample for sample.
    paired_reference_id: str | None = None
    #: Name of the person or original recording behind this one. Recordings with the same name
    #: count as one in the statistics. ``None`` uses what is known, see :mod:`.design`.
    source: str | None = Field(default=None, min_length=1, max_length=120)


class ExperimentConfig(BaseModel):
    """Full factorial design: recordings x noise conditions x seeds x methods."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    recordings: list[RecordingSelection] = Field(min_length=1, max_length=200)
    noise_conditions: list[NoiseConfig] = Field(default_factory=list, max_length=50)
    #: Also run every method without added noise, which measures pure filter distortion.
    include_clean_condition: bool = False
    seeds: list[int] = Field(default_factory=lambda: [1], min_length=1, max_length=500)
    methods: list[MethodConfig] = Field(min_length=1, max_length=30)
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)
    #: The metric that answers the question, fixed before the results are known.
    primary_metric: str | None = None
    #: Keep the signals of every run. Without them they are recomputed from the configuration.
    store_signals: bool = True

    @field_validator("primary_metric")
    @classmethod
    def _known_metric(cls, value: str | None) -> str | None:
        if value is not None and value not in METRICS:
            raise ValueError(f"unknown metric '{value}'")
        return value

    @field_validator("seeds")
    @classmethod
    def _valid_seeds(cls, seeds: list[int]) -> list[int]:
        if len(set(seeds)) != len(seeds):
            raise ValueError("seeds must be unique; a repeated seed repeats the same noise")
        if any(not 0 <= seed < 2**32 for seed in seeds):
            raise ValueError("seeds must lie between 0 and 2^32 - 1")
        return seeds

    @model_validator(mode="after")
    def _consistent(self) -> ExperimentConfig:
        for title, labels in (
            ("method", [item.label for item in self.methods]),
            ("noise condition", [item.label for item in self.noise_conditions]),
        ):
            if len(set(labels)) != len(labels):
                raise ValueError(f"every {title} needs a unique label")
        if len({item.model_dump_json() for item in self.recordings}) != len(self.recordings):
            raise ValueError("the same segment of a recording is listed twice")
        if CLEAN_LABEL in {item.label for item in self.noise_conditions}:
            raise ValueError(f"the label '{CLEAN_LABEL}' is reserved")
        if self.noise_conditions and any(item.paired_reference_id for item in self.recordings):
            raise ValueError(
                "a recording with a paired clean reference already contains noise; do not add more"
            )
        chosen = self.evaluation.metrics
        if self.primary_metric and chosen is not None and self.primary_metric not in chosen:
            raise ValueError("the primary metric is not among the selected metrics")
        if self.run_count() > MAX_RUNS:
            raise ValueError(f"the design has {self.run_count()} runs; the limit is {MAX_RUNS}")
        return self

    def run_count(self) -> int:
        noisy = len(self.noise_conditions) * len(self.seeds)
        clean = 1 if self.include_clean_condition or not self.noise_conditions else 0
        return len(self.recordings) * (noisy + clean) * len(self.methods)

    def digest(self) -> str:
        """SHA-256 of the scientific content. Name, description and storage do not count.

        The fields that version 0.5.0 added count only if they are set, so that the digests of
        earlier experiments can still be reproduced.
        """
        content = self.model_dump(mode="json", exclude={"name", "description", "store_signals"})
        if content["primary_metric"] is None:
            del content["primary_metric"]
        for selection in content["recordings"]:
            if selection["source"] is None:
                del selection["source"]
        canonical = json.dumps(content, sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(canonical.encode()).hexdigest()


CLEAN_LABEL = "No added noise"
