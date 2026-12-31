"""Filtered signals stored as recordings of their own, with the history that produced them."""

from __future__ import annotations

from typing import Any

import numpy as np

from .. import __version__
from ..core import Recording, array_digest
from ..evaluation import EvaluationConfig
from ..noise_models import NoiseConfig
from .attribution import attribute_error
from .config import MethodConfig, RecordingSelection
from .environment import environment
from .noisy import segment_annotations
from .runner import (
    RecordingProvider,
    build_condition,
    evaluate_signal,
    process_and_evaluate,
)


def processed_recording(
    selection: RecordingSelection,
    method: MethodConfig,
    provider: RecordingProvider,
    *,
    noise: NoiseConfig | None = None,
    seed: int = 1,
    evaluation: EvaluationConfig | None = None,
    name: str | None = None,
) -> Recording:
    """Apply a method to a segment and return the output as a new recording.

    The source is only read. ``metadata["processing"]`` holds everything needed to compute the
    output again: source with digest, segment, added noise with seed, every step with its resolved
    parameters and version, the mode, and the library versions. It also holds the evaluation
    against the reference that existed *here*. The new recording itself has none, because the
    output of an algorithm must never serve as clean reference.
    """
    evaluation = evaluation or EvaluationConfig()
    condition = build_condition(selection, noise, seed, provider)
    source, (i0, i1) = condition.recording, condition.bounds
    before = evaluate_signal(condition, condition.signal, evaluation)
    chain, after = process_and_evaluate(condition, method, evaluation)
    processing: dict[str, Any] = {
        "method": method.model_dump(mode="json"),
        "processing_class": chain.processing_class,
        "steps": chain.steps,
        "fs_hz": condition.fs,
        "source_recording_id": selection.recording_id,
        "source_name": source.name,
        "source_digest": source.digest(),
        "selection": selection.model_dump(mode="json"),
        "noise": None if noise is None else noise.model_dump(mode="json"),
        "noise_components": condition.noise.details if condition.noise else [],
        "seed": seed if noise is not None else None,
        "input_digest": array_digest(condition.signal),
        "output_digest": array_digest(chain.output),
        "uses_privileged_reference": chain.uses_privileged_reference,
        "warnings": chain.warnings,
        "evaluation": {
            "configuration": evaluation.model_dump(mode="json"),
            "reference_kind": condition.reference_kind,
            "window_s": list(after.window_s),
            "input_metrics": before.values,
            "output_metrics": after.values,
            "unavailable": after.unavailable,
            "error_breakdown": attribute_error(condition, method, chain, evaluation),
        },
        "engine_version": __version__,
        "environment": environment(),
    }
    steps = tuple(
        {"operation": "apply_algorithm", "algorithm": step["algorithm"],
         "version": step["version"], "parameters": step["parameters"],
         "processing_class": step["processing_class"]}
        for step in chain.steps
    )
    return Recording(
        name=name or f"{source.name}, {method.label}",
        signals=chain.output[:, np.newaxis],
        fs=source.fs,
        channel_names=(source.channel_names[selection.channel],),
        units=(condition.unit,),
        origin=source.origin,
        source_format="processing",
        annotations=segment_annotations(source, i0, i1),
        metadata={"processing": processing},
        provenance=(*source.provenance, *condition.provenance, *steps),
        start_time_s=None if source.start_time_s is None else source.start_time_s + i0 / source.fs,
        warnings=(*source.warnings, *chain.warnings),
    )
