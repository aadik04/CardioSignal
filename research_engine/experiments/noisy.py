"""Noisy recordings that keep the signal and the noise they were made from."""

from __future__ import annotations

from typing import Any

import numpy as np

from .. import __version__
from ..core import Annotations, GroundTruth, Recording
from ..noise_models import NoiseConfig
from .config import RecordingSelection
from .runner import RecordingProvider, build_condition


def segment_annotations(source: Recording, i0: int, i1: int) -> Annotations | None:
    """Annotations inside ``[i0, i1)``, counted from the start of the segment."""
    if source.annotations is None:
        return None
    samples = np.asarray(source.annotations.samples, dtype=np.int64)
    inside = np.flatnonzero((samples >= i0) & (samples < i1))
    return Annotations(samples[inside] - i0,
                       tuple(source.annotations.symbols[k] for k in inside),
                       source.annotations.source)


def noisy_recording(
    selection: RecordingSelection,
    noise: NoiseConfig,
    seed: int,
    provider: RecordingProvider,
    *,
    name: str | None = None,
) -> Recording:
    """Add noise to a segment and return the result as a recording of its own.

    The recording carries the clean segment, the noise and every noise component as ground truth.
    The metadata hold the complete noise configuration, the seed and the digest of the source, so
    that calling this function again with them gives a bit-identical recording. The output of an
    algorithm is refused as source, because it is not a clean signal.
    """
    condition = build_condition(selection, noise, seed, provider)
    source, (i0, i1) = condition.recording, condition.bounds
    assert condition.noise is not None
    added: dict[str, Any] = {
        "label": noise.label,
        "seed": seed,
        "configuration": noise.model_dump(mode="json"),
        "components": condition.noise.details,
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
        annotations=segment_annotations(source, i0, i1),
        metadata={"added_noise": added},
        provenance=(*source.provenance, *condition.provenance),
        ground_truth=GroundTruth(condition.original[:, np.newaxis],
                                 condition.noise.noise[:, np.newaxis],
                                 tuple(part[:, np.newaxis] for part in condition.noise.components)),
        start_time_s=None if source.start_time_s is None else source.start_time_s + i0 / source.fs,
        warnings=source.warnings,
    )
