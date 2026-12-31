"""Stored, reproducible experiments."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Response

from research_engine.core import InvalidParameterError
from research_engine.experiments import ExperimentConfig
from research_engine.visualization import MEDIA_TYPES, FigureFormat, Trace, waveform_figure

from ..schemas.requests import View
from .dependencies import ServicesDep
from .recordings import attachment

router = APIRouter(prefix="/experiments", tags=["experiments"])

Seconds = Annotated[float | None, Query(allow_inf_nan=False)]


@router.get("")
def list_experiments(services: ServicesDep) -> list[dict[str, Any]]:
    return services.experiments.all()


@router.post("", status_code=202)
def submit(config: ExperimentConfig, services: ServicesDep) -> dict[str, Any]:
    """Queue an experiment. It always receives a new identifier."""
    return services.experiments.submit(config)


@router.get("/{experiment_id}")
def get_experiment(experiment_id: str, services: ServicesDep) -> dict[str, Any]:
    return services.experiments.get(experiment_id)


@router.get("/{experiment_id}/runs")
def get_runs(experiment_id: str, services: ServicesDep) -> list[dict[str, Any]]:
    return services.experiments.runs(experiment_id)


@router.post("/{experiment_id}/repeat", status_code=202)
def repeat(experiment_id: str, services: ServicesDep) -> dict[str, Any]:
    return services.experiments.repeat(experiment_id)


@router.post("/{experiment_id}/cancel")
def cancel(experiment_id: str, services: ServicesDep) -> dict[str, Any]:
    return services.experiments.cancel(experiment_id)


@router.get("/{experiment_id}/verification")
def verification(experiment_id: str, services: ServicesDep) -> dict[str, Any]:
    return services.experiments.verification(experiment_id)


@router.get("/{experiment_id}/summary")
def summary(
    experiment_id: str,
    services: ServicesDep,
    metric: str,
    baseline: str | None = None,
    confidence: Annotated[float, Query(gt=0, lt=1)] = 0.95,
) -> dict[str, Any]:
    return services.experiments.summary(experiment_id, metric, baseline, confidence)


@router.get("/{experiment_id}/comparison")
def comparison(
    experiment_id: str,
    services: ServicesDep,
    run_index: Annotated[int, Query(ge=0)],
    methods: Annotated[list[str] | None, Query()] = None,
    start_s: Seconds = None,
    end_s: Seconds = None,
    max_points: Annotated[int, Query(ge=200, le=50000)] = 4000,
    spectrograms: bool = False,
) -> dict[str, Any]:
    view = View(start_s=start_s, end_s=end_s, max_points=max_points, spectrograms=spectrograms)
    return services.experiments.comparison(experiment_id, run_index, methods, view)


@router.get("/{experiment_id}/export.csv")
def export_csv(experiment_id: str, services: ServicesDep) -> Response:
    return Response(services.experiments.export_csv(experiment_id), media_type="text/csv",
                    headers=attachment(f"{experiment_id}.csv"))


@router.get("/{experiment_id}/export.json")
def export_json(experiment_id: str, services: ServicesDep) -> Response:
    return Response(services.experiments.export_json(experiment_id),
                    media_type="application/json", headers=attachment(f"{experiment_id}.json"))


@router.get("/{experiment_id}/runs/{run_index}/signals.npz")
def export_signals(experiment_id: str, run_index: int, services: ServicesDep) -> Response:
    return Response(services.experiments.export_signals(experiment_id, run_index),
                    media_type="application/octet-stream",
                    headers=attachment(f"{experiment_id}_run{run_index}.npz"))


@router.get("/{experiment_id}/runs/{run_index}/figure")
def figure(
    experiment_id: str,
    run_index: int,
    services: ServicesDep,
    file_format: Annotated[FigureFormat, Query(alias="format")] = "pdf",
    start_s: float | None = None,
    end_s: float | None = None,
) -> Response:
    """Publication figure of one run, drawn from full-resolution data."""
    condition, chain, reproduced = services.experiments.recompute(experiment_id, run_index)
    run = next(r for r in services.experiments.runs(experiment_id) if r["index"] == run_index)
    fs, first = condition.fs, condition.bounds[0]
    i0 = 0 if start_s is None else round(start_s * fs) - first
    i1 = condition.signal.size if end_s is None else round(end_s * fs) - first
    if not 0 <= i0 < i1 <= condition.signal.size or i1 - i0 < fs:
        raise InvalidParameterError(
            "The figure interval must lie inside the segment and last at least one second."
        )
    traces = [Trace("Input", condition.signal[i0:i1], "#666666"),
              Trace(run["method"], chain.output[i0:i1], "#257de0")]
    if condition.reference is not None:
        traces.insert(0, Trace("Reference", condition.reference[i0:i1], "#00b894"))
    origin = "Synthetic ECG" if condition.recording.origin == "synthetic" else "Recorded ECG"
    caption = (
        f"{origin}: {condition.recording.name}. Condition: {condition.noise_label}"
        # The label of stored noise names the seed that it was made with.
        f"{'' if condition.stored_noise else f', seed {condition.seed}'}. "
        f"{experiment_id}, run {run_index}"
        + ("." if reproduced else ". Recomputed output differs from the stored run.")
    )
    content = waveform_figure(traces, fs, condition.unit, start_s=(first + i0) / fs,
                              caption=caption, file_format=file_format)
    return Response(content, media_type=MEDIA_TYPES[file_format],
                    headers=attachment(f"{experiment_id}_run{run_index}.{file_format}"))
