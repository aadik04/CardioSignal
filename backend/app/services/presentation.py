"""Conversion of engine results to JSON. Decimation here affects display only."""

from __future__ import annotations

import math
from dataclasses import asdict, is_dataclass
from typing import Any

import numpy as np

from research_engine.core import ALGORITHMS, EngineError, FloatArray
from research_engine.evaluation import (
    REFERENCE_EXPLANATIONS,
    EvaluationConfig,
    EvaluationReport,
    amplitude_spectrum,
    power_spectral_density,
    spectrogram,
)
from research_engine.experiments import ChainResult, Condition, MethodConfig
from research_engine.filtering import analyse_response
from research_engine.visualization import minmax_indices

from ..schemas.requests import SpectrumRequest, View


def clean(value: Any) -> Any:
    """Recursively replace NumPy types and turn non-finite numbers into ``None``."""
    if is_dataclass(value) and not isinstance(value, type):
        return clean(asdict(value))
    if isinstance(value, dict):
        return {str(key): clean(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(item) for item in value]
    if isinstance(value, np.ndarray):
        return clean(value.tolist())
    if isinstance(value, np.generic):
        return clean(value.item())
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def display_numbers(values: FloatArray) -> list[float | None]:
    """Seven significant digits: more than a screen can show, less than full precision."""
    return [float(f"{v:.7g}") if math.isfinite(v) else None for v in values.tolist()]


def trace(x: FloatArray, fs: float, offset_s: float, max_points: int) -> dict[str, Any]:
    """Waveform for display, with a statement of whether it was decimated."""
    index = minmax_indices(x, max_points)
    return {
        "t": [round(float(value), 7) for value in offset_s + index / fs],
        "y": display_numbers(x[index]),
        "decimated": bool(index.size < x.size),
        "total_samples": int(x.size),
    }


def psd(x: FloatArray, fs: float, segment_s: float = 4.0) -> dict[str, Any]:
    spectrum = power_spectral_density(x, fs, segment_s)
    return {"f": display_numbers(spectrum.frequencies), "p": display_numbers(spectrum.values),
            "settings": spectrum.settings}


def spectrogram_view(
    x: FloatArray, fs: float, offset_s: float, window_s: float = 0.5, max_columns: int = 600
) -> dict[str, Any]:
    """Spectrogram in dB, or the reason why the segment has none."""
    try:
        gram = spectrogram(x, fs, window_s, max_columns=max_columns)
    except EngineError as error:
        return {"spectrogram": None, "spectrogram_unavailable": str(error)}
    with np.errstate(divide="ignore"):
        decibel = 10 * np.log10(gram.values)
    return {
        "spectrogram": {
            "t": display_numbers(gram.times + offset_s),
            "f": display_numbers(gram.frequencies),
            "db": [[round(v, 2) if math.isfinite(v) else None for v in row]
                   for row in decibel.tolist()],
            "settings": gram.settings,
        },
        "spectrogram_unavailable": None,
    }


def view_range(condition: Condition, view: View) -> tuple[int, int]:
    """Visible part of the segment, in samples. Times count from the recording start."""
    start_s, end_s = view.start_s, view.end_s
    n, fs = condition.signal.size, condition.fs
    origin = condition.bounds[0] / fs
    i0 = 0 if start_s is None else max(0, min(n - 2, math.floor((start_s - origin) * fs)))
    i1 = n if end_s is None else max(i0 + 2, min(n, math.ceil((end_s - origin) * fs) + 1))
    return i0, i1


def condition_view(condition: Condition, view: View) -> dict[str, Any]:
    i0, i1 = view_range(condition, view)
    fs, offset = condition.fs, (condition.bounds[0] + i0) / condition.fs

    def show(x: FloatArray) -> dict[str, Any]:
        return trace(x[i0:i1], fs, offset, view.max_points)

    noise = condition.noise
    result: dict[str, Any] = {
        "recording_id": condition.selection.recording_id,
        "recording_name": condition.recording.name,
        "origin": condition.recording.origin,
        "channel": condition.selection.channel,
        "unit": condition.unit,
        "fs": fs,
        "segment_s": [condition.bounds[0] / fs, condition.bounds[1] / fs],
        "noise_label": condition.noise_label,
        "seed": condition.seed,
        "reference_kind": condition.reference_kind,
        "reference_explanation": REFERENCE_EXPLANATIONS[condition.reference_kind],
        "notes": condition.notes,
        "signal": show(condition.signal),
        "signal_psd": psd(condition.signal, fs),
        "reference": None,
        "reference_psd": None,
        "noise": None,
    }
    if condition.reference is not None:
        result["reference"] = show(condition.reference)
        result["reference_psd"] = psd(condition.reference, fs)
    if noise is not None:
        result["noise"] = {
            "waveform": show(noise.noise),
            "psd": psd(noise.noise, fs),
            "components": [
                detail | {"waveform": show(part) if len(noise.components) > 1 else None}
                for detail, part in zip(noise.details, noise.components, strict=True)
            ],
            "achieved": noise.achieved,
            "check": condition.snr_check,
            "stored": condition.stored_noise,
        }
    if condition.beats is not None:
        visible = condition.beats[(condition.beats >= i0) & (condition.beats < i1)]
        result["beats_s"] = ((condition.bounds[0] + visible) / fs).tolist()
    else:
        result["beats_s"] = None
    if view.spectrograms:
        origin = condition.bounds[0] / fs
        result["signal_spectrogram"] = spectrogram_view(condition.signal, fs, origin,
                                                        max_columns=300)
        result["reference_spectrogram"] = (
            None if condition.reference is None
            else spectrogram_view(condition.reference, fs, origin, max_columns=300)
        )
        result["noise_spectrogram"] = (
            None if noise is None else spectrogram_view(noise.noise, fs, origin, max_columns=300)
        )
    return clean(result)


def method_view(
    condition: Condition,
    method: MethodConfig,
    chain: ChainResult,
    before: EvaluationReport,
    after: EvaluationReport,
    breakdown: dict[str, Any] | None,
    view: View,
) -> dict[str, Any]:
    i0, i1 = view_range(condition, view)
    offset = (condition.bounds[0] + i0) / condition.fs

    def show(x: FloatArray) -> dict[str, Any]:
        return trace(x[i0:i1], condition.fs, offset, view.max_points)

    reference = condition.reference
    result = {
        "label": method.label,
        "status": "completed",
        "output": show(chain.output),
        "output_psd": psd(chain.output, condition.fs),
        # What was removed needs no reference. Heartbeats in it are a sign of distortion.
        "removed": show(condition.signal - chain.output),
        # The error signal shows where a method distorts, which no single number does.
        "residual": None if reference is None else show(chain.output - reference),
        "traces": {name: show(values) for name, values in chain.traces.items()},
        "processing_class": chain.processing_class,
        "uses_privileged_reference": chain.uses_privileged_reference,
        "settling_s": chain.settling_s,
        "elapsed_s": chain.elapsed_s,
        "steps": chain.steps,
        "warnings": chain.warnings,
        "input_metrics": before.values,
        "output_metrics": after.values,
        "unavailable": after.unavailable,
        "beat_counts": after.beat_counts,
        "band_powers": after.band_powers,
        "evaluation_window_s": after.window_s,
        "error_breakdown": breakdown,
        "average_beat": average_beat_view(after),
    }
    if view.spectrograms:
        result["output_spectrogram"] = spectrogram_view(
            chain.output, condition.fs, condition.bounds[0] / condition.fs, max_columns=300
        )
    return clean(result)


def average_beat_view(report: EvaluationReport) -> dict[str, Any] | None:
    """Both average beats, each measured from its isoelectric level so that they can be overlaid."""
    if report.average_beats is None:
        return None
    reference, output = report.average_beats
    return {
        "t": display_numbers(reference.time_s),
        "reference": display_numbers(reference.values - reference.isoelectric_level()),
        "output": display_numbers(output.values - output.isoelectric_level()),
        "beats": reference.beats,
    }


def failed_method(label: str, error: EngineError) -> dict[str, Any]:
    return {"label": label, "status": "failed",
            "error": {"code": error.code, "message": str(error)}}


def spectrum_view(
    x: FloatArray, fs: float, offset_s: float, options: SpectrumRequest
) -> dict[str, Any]:
    """All frequency-domain views of one segment."""
    amplitude = amplitude_spectrum(x, fs, options.window)
    index = minmax_indices(amplitude.values, options.max_points)
    result = {
        "amplitude": {
            "f": display_numbers(amplitude.frequencies[index]),
            "a": display_numbers(amplitude.values[index]),
            "decimated": bool(index.size < amplitude.values.size),
            "settings": amplitude.settings,
        },
        "psd": psd(x, fs, options.welch_segment_s),
        **spectrogram_view(x, fs, offset_s, options.spectrogram_window_s),
    }
    return clean(result)


def response_view(method: MethodConfig, fs: float) -> dict[str, Any]:
    """Combined frequency response of a chain, or the reason why none exists."""
    steps = [(ALGORITHMS.get(step.algorithm), step.parameters) for step in method.steps]
    analysis = analyse_response(steps, fs)
    if analysis is None:
        name = next(algorithm.name for algorithm, params in steps
                    if algorithm.frequency_response(params, fs, np.array([fs / 8])) is None)
        return {"label": method.label, "available": False,
                "reason": f"{name} is signal-dependent, not a linear time-invariant filter, so it "
                          "has no fixed frequency response."}
    delay = analysis.group_delay_ms
    return clean({
        "label": method.label,
        "available": True,
        "f": display_numbers(analysis.frequencies),
        # A gain of zero has no finite level; -200 dB stands for it.
        "magnitude_db": [round(max(v, -200.0), 3) for v in analysis.magnitude_db.tolist()],
        "phase_deg": display_numbers(analysis.phase_deg),
        "group_delay_ms": None if delay is None else display_numbers(delay),
        "designs": [
            {"name": item.name, "order": item.facts.order,
             "order_explanation": item.facts.order_explanation, "passes": item.facts.passes,
             "marks": [asdict(mark) for mark in item.facts.marks],
             "promises": [{"label": label, "value": value}
                          for label, value in item.facts.promises]}
            for item in analysis.designs
        ],
        "half_power_hz": analysis.half_power_hz,
        "peak_gain_db": round(analysis.peak_gain_db, 4),
        "qrs_delay_ms": analysis.qrs_delay_ms,
        "qrs_delay_variation_ms": analysis.qrs_delay_variation_ms,
    })


__all__ = ["EvaluationConfig", "clean", "condition_view", "failed_method", "method_view", "psd",
           "response_view", "spectrum_view", "trace"]
