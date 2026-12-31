"""Construction of reference inputs for adaptive filters.

A reference is an assumption about what can be measured. Each kind states whether it uses
information that would not exist outside a controlled experiment.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field

from ..core import FloatArray, InvalidParameterError, MissingReferenceError, as_signal

ReferenceKind = Literal["sinusoid", "channel", "simulated_sensor", "delayed_input"]


class ReferenceConfig(BaseModel):
    """How the reference input is obtained."""

    model_config = ConfigDict(extra="forbid")

    kind: ReferenceKind
    #: ``sinusoid``: assumed mains frequency.
    frequency_hz: float = Field(default=60.0, gt=0, allow_inf_nan=False)
    #: ``channel``: index of the second channel of the same recording.
    channel: int | None = Field(default=None, ge=0)
    #: ``delayed_input``: decorrelation delay.
    delay_ms: float = Field(default=100.0, gt=0, allow_inf_nan=False)
    #: ``simulated_sensor``: FIR path from the noise source to the sensor.
    path: list[float] = Field(default_factory=lambda: [1.0], min_length=1, max_length=256)
    #: ``simulated_sensor``: RMS of independent sensor noise relative to the reference RMS.
    sensor_noise_ratio: float = Field(default=0.1, ge=0, le=100, allow_inf_nan=False)
    #: ``simulated_sensor``: fraction of the clean ECG that leaks into the sensor.
    ecg_leakage: float = Field(default=0.0, ge=0, le=10, allow_inf_nan=False)
    #: ``simulated_sensor``: which noise component is sensed. ``None`` senses the total.
    noise_component: int | None = Field(default=None, ge=0)


@dataclass
class ReferenceContext:
    """Signals from which a reference may be built."""

    fs: float
    signal: FloatArray
    clean: FloatArray | None = None
    noise: FloatArray | None = None
    noise_components: list[FloatArray] = field(default_factory=list)
    channel_provider: Callable[[int], FloatArray] | None = None
    primary_channel: int | None = None
    seed: int = 0


@dataclass
class ReferenceSignal:
    values: FloatArray
    description: str
    #: True when the reference was derived from the known injected noise.
    privileged: bool
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"description": self.description, "privileged": self.privileged,
                "warnings": self.warnings}


def build_reference(config: ReferenceConfig, context: ReferenceContext) -> ReferenceSignal:
    """Create the reference input or explain why it cannot exist."""
    n, fs = context.signal.size, context.fs
    if config.kind == "sinusoid":
        if config.frequency_hz >= fs / 2:
            raise InvalidParameterError(
                f"The reference frequency must be below the Nyquist frequency ({fs / 2:g} Hz)."
            )
        t = np.arange(n) / fs
        return ReferenceSignal(
            np.sin(2.0 * math.pi * config.frequency_hz * t),
            f"Synthesised unit sinusoid at {config.frequency_hz:g} Hz", False,
        )

    if config.kind == "delayed_input":
        delay = round(config.delay_ms * 1e-3 * fs)
        if not 1 <= delay < n:
            raise InvalidParameterError(
                f"A delay of {config.delay_ms:g} ms is {delay} samples; it must be at least one "
                "sample and shorter than the segment."
            )
        values = np.concatenate((np.zeros(delay), context.signal[:-delay]))
        return ReferenceSignal(
            values, f"Input delayed by {1e3 * delay / fs:.1f} ms (adaptive line enhancer)", False,
            ["The ECG is itself quasi-periodic, so part of it is predictable from its past and "
             "can be cancelled together with narrow-band interference."],
        )

    if config.kind == "channel":
        if config.channel is None:
            raise MissingReferenceError("Select which channel serves as the reference.")
        if context.channel_provider is None:
            raise MissingReferenceError("This signal has no other channels to use as reference.")
        if config.channel == context.primary_channel:
            raise MissingReferenceError(
                "The reference channel is the channel being cleaned. The filter would cancel "
                "the signal itself."
            )
        return ReferenceSignal(
            as_signal(context.channel_provider(config.channel), name="reference channel"),
            f"Channel {config.channel} of the same recording", False,
            ["Another ECG lead contains the heartbeat. The filter cancels whatever is correlated "
             "with the reference, including the ECG."],
        )

    if context.noise is None:
        raise MissingReferenceError(
            "A simulated reference sensor observes the injected noise. This condition has no "
            "injected noise, so there is nothing it could observe."
        )
    if config.noise_component is None:
        source = context.noise
    elif config.noise_component < len(context.noise_components):
        source = context.noise_components[config.noise_component]
    else:
        raise MissingReferenceError(
            f"Noise component {config.noise_component} does not exist in this condition."
        )
    path = np.asarray(config.path, dtype=np.float64)
    if not np.isfinite(path).all() or not np.any(path):
        raise InvalidParameterError("The sensor path must contain finite, non-zero weights.")
    values = np.convolve(source, path)[:n]
    if config.sensor_noise_ratio > 0:
        # A dedicated stream, so the sensor noise is independent of every noise component.
        rng = np.random.default_rng(np.random.SeedSequence(context.seed, spawn_key=(10_000,)))
        rms = float(np.sqrt(np.mean(values**2)))
        values = values + config.sensor_noise_ratio * rms * rng.standard_normal(n)
    if config.ecg_leakage > 0:
        if context.clean is None:
            raise MissingReferenceError("ECG leakage needs the clean signal.")
        values = values + config.ecg_leakage * context.clean
    ideal = config.sensor_noise_ratio == 0 and config.ecg_leakage == 0
    return ReferenceSignal(
        values,
        "Simulated sensor observing the injected noise"
        + (" without error (oracle upper bound)" if ideal else ""),
        True,
        ["This reference is derived from the known injected noise. A real recording offers no "
         "such signal, so the result is not evidence of performance without a sensor."],
    )
