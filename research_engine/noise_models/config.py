"""Declarative description of a noise condition."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SnrDefinition = Literal["power", "qrs_amplitude"]


class NoiseComponentConfig(BaseModel):
    """One noise source.

    ``weight`` is the relative noise *power* of the component when the total is scaled to an
    SNR. ``rms_amplitude`` is its RMS value in signal units when amplitudes are given directly.
    """

    model_config = ConfigDict(extra="forbid")

    type: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    weight: float = Field(default=1.0, gt=0, allow_inf_nan=False)
    rms_amplitude: float = Field(default=0.1, gt=0, allow_inf_nan=False)
    onset_s: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    duration_s: float | None = Field(default=None, gt=0, allow_inf_nan=False)


class NoiseConfig(BaseModel):
    """A noise condition: components plus the rule that sets their level.

    The random seed is not part of this object. It belongs to the run, so the same condition
    can be repeated with independent realisations.
    """

    model_config = ConfigDict(extra="forbid")

    label: str = Field(default="Noise", min_length=1, max_length=120)
    components: list[NoiseComponentConfig] = Field(min_length=1, max_length=12)
    level_mode: Literal["snr", "amplitude"] = "snr"
    target_snr_db: float | None = Field(default=10.0, ge=-60, le=120)
    snr_definition: SnrDefinition = "power"
    snr_scope: Literal["segment", "active"] = "segment"

    @model_validator(mode="after")
    def _level_is_defined(self) -> NoiseConfig:
        if self.level_mode == "snr" and self.target_snr_db is None:
            raise ValueError("target_snr_db is required when level_mode is 'snr'")
        return self
