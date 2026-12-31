"""Stored, reproducible experiments."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from research_engine.core import InvalidParameterError
from research_engine.experiments import ExperimentConfig
from research_engine.experiments.analysis import Correction
from research_engine.visualization import (
    MEDIA_TYPES,
    FigureFormat,
    SummaryKind,
    Trace,
    summary_figure,
    waveform_figure,
)

from ..schemas.requests import AnalysisOptions, View
from ..schemas.responses import OverviewOut, ReviewOut, SummaryOut
from .dependencies import ServicesDep
from .recordings import attachment

router = APIRouter(prefix="/experiments", tags=["experiments"])

Seconds = Annotated[float | None, Query(allow_inf_nan=False)]
Labels = Annotated[list[str] | None, Query()]


def _options(
    baseline: str | None = None,
    confidence: Annotated[float, Query(gt=0, lt=1)] = 0.95,
    correction: Correction = "condition",
    methods: Labels = None,
    conditions: Labels = None,
    recordings: Labels = None,
) -> AnalysisOptions:
    return AnalysisOptions(baseline=baseline, confidence=confidence, correction=correction,
                           methods=methods, conditions=conditions, recordings=recordings)


Options = Annotated[AnalysisOptions, Depends(_options)]


@router.get("")
def list_experiments(services: ServicesDep) -> list[dict[str, Any]]:
    return services.experiments.all()


@router.post("", status_code=202)
def submit(config: ExperimentConfig, services: ServicesDep) -> dict[str, Any]:
    """Queue an experiment. It always receives a new identifier."""
    return services.experiments.submit(config)


@router.post("/review", response_model=ReviewOut)
def review(config: ExperimentConfig, services: ServicesDep) -> dict[str, Any]:
    """Check a design before it runs. Nothing is stored."""
    return services.experiments.review(config)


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


@router.get("/{experiment_id}/overview", response_model=OverviewOut)
def overview(experiment_id: str, services: ServicesDep) -> dict[str, Any]:
    """Metrics, conditions and recordings that can be selected for an analysis."""
    return services.experiments.overview(experiment_id)


@router.get("/{experiment_id}/summary", response_model=SummaryOut)
def summary(
    experiment_id: str, services: ServicesDep, metric: str, options: Options
) -> dict[str, Any]:
    """Statistics of one metric per condition, with paired comparisons."""
    return services.experiments.summary(experiment_id, metric, options)


@router.get("/{experiment_id}/summary/figure")
def summary_as_figure(
    experiment_id: str,
    services: ServicesDep,
    metric: str,
    options: Options,
    kind: SummaryKind = "points",
    file_format: Annotated[FigureFormat, Query(alias="format")] = "pdf",
) -> Response:
    """Publication figure of one metric."""
    [analysis] = services.experiments.analyses(experiment_id, [metric], options)
    content = summary_figure(analysis, kind, caption=f"Experiment {experiment_id}.",
                             file_format=file_format)
    return Response(content, media_type=MEDIA_TYPES[file_format],
                    headers=attachment(f"{experiment_id}_{metric}_{kind}.{file_format}"))


@router.get("/{experiment_id}/table", response_model=list[SummaryOut])
def table(
    experiment_id: str, services: ServicesDep, metrics: Annotated[list[str], Query(min_length=1)],
    options: Options,
) -> list[dict[str, Any]]:
    """Statistics of several metrics, for a table of methods against metrics."""
    return services.experiments.table(experiment_id, metrics, options)


@router.get("/{experiment_id}/tables/{kind}.csv")
def export_table(
    experiment_id: str, kind: Literal["summary", "comparisons"], services: ServicesDep,
    options: Options, metrics: Labels = None,
) -> Response:
    """Statistics or paired comparisons as a flat table. Without ``metrics``, all of them."""
    content = services.experiments.export_table(experiment_id, kind, metrics, options)
    return Response(content, media_type="text/csv",
                    headers=attachment(f"{experiment_id}_{kind}.csv"))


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


@router.get("/{experiment_id}/design.json")
def export_design(experiment_id: str, services: ServicesDep) -> Response:
    """The design as a file that can be loaded again, also in another project."""
    return Response(services.experiments.export_design(experiment_id),
                    media_type="application/json",
                    headers=attachment(f"{experiment_id}_design.json"))


@router.get("/{experiment_id}/package.zip")
def export_package(
    experiment_id: str, services: ServicesDep, signals: bool = False
) -> FileResponse:
    """Design, results, tables, figures and an explanation of every column in one file."""
    path = services.experiments.export_package(experiment_id, signals)
    return FileResponse(path, media_type="application/zip",
                        headers=attachment(f"{experiment_id}.zip"),
                        background=BackgroundTask(path.unlink, missing_ok=True))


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
    data = services.experiments.signals(experiment_id, run_index)
    run = next(r for r in services.experiments.runs(experiment_id) if r["index"] == run_index)
    about = services.recordings.facts(run["recording_id"])
    fs, first = data.fs, data.first_sample
    i0 = 0 if start_s is None else round(start_s * fs) - first
    i1 = data.input.size if end_s is None else round(end_s * fs) - first
    if not 0 <= i0 < i1 <= data.input.size or i1 - i0 < fs:
        raise InvalidParameterError(
            "The figure interval must lie inside the segment and last at least one second."
        )
    traces = [Trace("Input", data.input[i0:i1], "#666666"),
              Trace(run["method"], data.output[i0:i1], "#257de0")]
    if data.reference is not None:
        traces.insert(0, Trace("Reference", data.reference[i0:i1], "#00b894"))
    origin = "Synthetic ECG" if about.origin == "synthetic" else "Recorded ECG"
    if about.noise is not None:
        condition = about.noise.label  # The label of noise in the recording names its level.
    else:
        condition = run["noise_label"]
        if data.noise is not None:
            condition += f", seed {run['seed']}"
    caption = (f"{origin}: {about.name}. Condition: {condition}. {experiment_id}, run {run_index}"
               + ("." if data.identical else ". Recomputed output differs from the stored run."))
    content = waveform_figure(traces, fs, about.units[run["selection"]["channel"]],
                              start_s=(first + i0) / fs, caption=caption, file_format=file_format)
    return Response(content, media_type=MEDIA_TYPES[file_format],
                    headers=attachment(f"{experiment_id}_run{run_index}.{file_format}"))
