"""Noisy recordings that keep the signal and the noise they were made from."""

from __future__ import annotations

from typing import Any

import numpy as np

from .. import __version__
from ..core import Annotations, GroundTruth, Recording
from ..noise_models import NoiseConfig
from .config import RecordingSelection
from .runner import RecordingProvider, build_condition


def noisy_recording(
    selection: RecordingSelection,
    noise: NoiseConfig,
    seed: int,
    provider: RecordingProvider,
    *,
    name: str | None = None,
) -> Recording:
    """Add noise to a segment and return the result as a recording of its own.

    The recording carries the clean segment and the noise as ground truth. Its metadata hold the
    complete noise configuration, the seed and the digest of the source, so that calling this
    function again with them gives a bit-identical recording.
    """
    condition = build_condition(selection, noise, seed, provider)
    source, (i0, i1) = condition.recording, condition.bounds
    assert condition.noise is not None
    annotations: Annotations | None = None
    if source.annotations is not None:
        samples = np.asarray(source.annotations.samples, dtype=np.int64)
        inside = np.flatnonzero((samples >= i0) & (samples < i1))
        annotations = Annotations(samples[inside] - i0,
                                  tuple(source.annotations.symbols[k] for k in inside),
                                  source.annotations.source)
    added: dict[str, Any] = {
        "label": noise.label,
        "seed": seed,
        "configuration": noise.model_dump(mode="json"),
        "achieved": condition.noise.achieved,
        "snr_check": condition.snr_check,
        "source_recording_id": selection.recording_id,
        "source_name": source.name,
        "source_digest": source.digest(),
        "selection": selection.model_dump(mode="json"),
        "engine_version": __version__,
    }
    return Recording(
        name=name or f"{source.name} + {noise.label}",
        signals=condition.signal[:, np.newaxis],
        fs=source.fs,
        channel_names=(source.channel_names[selection.channel],),
        units=(condition.unit,),
        origin=source.origin,
        source_format="noise_injection",
        annotations=annotations,
        metadata={"added_noise": added},
        provenance=(*source.provenance, *condition.provenance),
        ground_truth=GroundTruth(condition.original[:, np.newaxis],
                                 condition.noise.noise[:, np.newaxis]),
        start_time_s=None if source.start_time_s is None else source.start_time_s + i0 / source.fs,
        warnings=source.warnings,
    )
