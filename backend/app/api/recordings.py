"""Recording import, inspection and export."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Annotated, Any, Literal

import numpy as np
from fastapi import APIRouter, File, Form, Query, Response, UploadFile

from research_engine.core import DataImportError, MissingReferenceError, segment_bounds
from research_engine.data import GROUND_TRUTH_MARK, PROCESSING_MARK

from ..schemas.requests import (
    DirectoryRequest,
    NoisyRequest,
    ProcessedRequest,
    SyntheticRequest,
    WfdbPathRequest,
)
from ..schemas.responses import FolderOut, RecordingOut, SavedRecordingOut, SignalOut
from ..services.presentation import clean, trace
from .dependencies import Services, ServicesDep

router = APIRouter(prefix="/recordings", tags=["recordings"])


async def _read(file: UploadFile, services: Services) -> bytes:
    limit = services.settings.max_upload_bytes
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise DataImportError(f"{file.filename} exceeds the {limit // 2**20} MB upload limit.")
    return content


@router.get("", response_model=list[RecordingOut])
def list_recordings(services: ServicesDep) -> list[dict[str, Any]]:
    return services.recordings.all()


@router.post("/synthetic", status_code=201, response_model=SavedRecordingOut)
def create_synthetic(body: SyntheticRequest, services: ServicesDep) -> dict[str, Any]:
    return services.recordings.create_synthetic(body.parameters, body.name)


@router.post("/noisy", status_code=201, response_model=SavedRecordingOut)
def create_noisy(body: NoisyRequest, services: ServicesDep) -> dict[str, Any]:
    """Add noise to a segment and store the clean signal, the noise and their sum."""
    return services.recordings.create_noisy(body.selection, body.noise, body.seed, body.name)


@router.post("/processed", status_code=201, response_model=SavedRecordingOut)
def create_processed(body: ProcessedRequest, services: ServicesDep) -> dict[str, Any]:
    """Apply a method to a segment and store the output with its complete history.

    The source stays unchanged. The result never serves as a clean reference.
    """
    return services.recordings.create_processed(
        body.selection, body.method, body.noise, body.seed, body.evaluation, body.name)


@router.post("/csv", status_code=201, response_model=SavedRecordingOut)
async def import_csv(
    services: ServicesDep,
    file: Annotated[UploadFile, File()],
    fs: Annotated[float | None, Form()] = None,
    time_unit: Annotated[Literal["s", "ms", "us"] | None, Form()] = None,
    units: Annotated[str | None, Form(max_length=20)] = None,
) -> dict[str, Any]:
    content = await _read(file, services)
    return services.recordings.import_csv(
        file.filename or "recording.csv", content, fs=fs, time_unit=time_unit,
        units=(units or "").strip() or None,
    )


@router.post("/wfdb", status_code=201, response_model=list[SavedRecordingOut])
async def import_wfdb(
    services: ServicesDep,
    files: Annotated[list[UploadFile], File()],
    annotator: Annotated[str | None, Form(pattern=r"^[A-Za-z0-9_]{1,16}$")] = "atr",
) -> list[dict[str, Any]]:
    contents = {file.filename or "": await _read(file, services) for file in files}
    return services.recordings.import_wfdb_files(contents, annotator)


@router.post("/wfdb/browse", response_model=FolderOut)
def browse(body: DirectoryRequest, services: ServicesDep) -> dict[str, Any]:
    """List the WFDB records in a local folder. Nothing is imported."""
    return {"directory": body.directory,
            "records": services.recordings.list_directory(body.directory)}


@router.post("/wfdb/import-path", status_code=201, response_model=SavedRecordingOut)
def import_path(body: WfdbPathRequest, services: ServicesDep) -> dict[str, Any]:
    return services.recordings.import_wfdb_path(body.directory, body.record, body.annotator,
                                                body.dataset)


@router.get("/{recording_id}", response_model=RecordingOut)
def get_recording(recording_id: str, services: ServicesDep) -> dict[str, Any]:
    return services.recordings.describe(recording_id)


@router.delete("/{recording_id}", status_code=204)
def delete_recording(recording_id: str, services: ServicesDep) -> None:
    services.recordings.delete(recording_id)


@router.get("/{recording_id}/signal", response_model=SignalOut)
def get_signal(
    recording_id: str,
    services: ServicesDep,
    channel: Annotated[int, Query(ge=0)] = 0,
    start_s: float | None = None,
    end_s: float | None = None,
    max_points: Annotated[int, Query(ge=200, le=50000)] = 4000,
    component: Literal["observed", "clean", "noise"] = "observed",
) -> dict[str, Any]:
    """Waveform of an interval for display. Missing samples appear as null.

    ``clean`` and ``noise`` exist for recordings to which this program added noise.
    """
    recording = services.recordings.get(recording_id)
    i0, i1 = segment_bounds(recording.n_samples, recording.fs, start_s, end_s)
    x = recording.channel(channel)[i0:i1]
    if component != "observed":
        if recording.ground_truth is None:
            raise MissingReferenceError(
                "This recording has no stored clean signal and noise. They exist only where noise "
                "was added in CardioSignal."
            )
        x = getattr(recording.ground_truth, component)[i0:i1, channel]
    beats = recording.beat_samples()
    visible = [] if beats is None else beats[(beats >= i0) & (beats < i1)] / recording.fs
    finite = x[np.isfinite(x)]
    return clean({
        **trace(x, recording.fs, i0 / recording.fs, max_points),
        "fs": recording.fs,
        "unit": recording.units[channel],
        "channel_name": recording.channel_names[channel],
        "component": component,
        "beats_s": visible,
        "statistics": {
            "minimum": finite.min() if finite.size else None,
            "maximum": finite.max() if finite.size else None,
            "mean": finite.mean() if finite.size else None,
            "sd": finite.std() if finite.size else None,
            "missing_samples": int(x.size - finite.size),
        },
    })


def attachment(name: str) -> dict[str, str]:
    """Download header with a file name reduced to safe ASCII characters."""
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", name).strip("_") or "export"
    return {"Content-Disposition": f'attachment; filename="{safe}"'}


@router.get("/{recording_id}/export")
def export_segment(
    recording_id: str, services: ServicesDep, start_s: float | None = None,
    end_s: float | None = None,
) -> Response:
    """All channels of an interval as CSV at full precision, in a form that can be re-imported.

    The first line is a comment with the origin, so that a synthetic signal stays labelled. A
    recording with added noise is written with its clean signal and noise, and a comment that
    describes the noise. A filtered recording carries its processing history as a comment.
    """
    recording = services.recordings.get(recording_id)
    i0, i1 = segment_bounds(recording.n_samples, recording.fs, start_s, end_s)
    buffer = io.StringIO()
    buffer.write(f"# origin: {recording.origin}\n")
    signals, prefixes = recording.signals, [""]
    if recording.ground_truth is not None:
        added = json.dumps(recording.metadata.get("added_noise", {}))
        buffer.write(f"{GROUND_TRUTH_MARK}\n# added noise: {added}\n")
        truth = recording.ground_truth
        signals, prefixes = np.hstack([signals, truth.clean, truth.noise]), ["", "clean ", "noise "]
    if recording.is_processed:
        history = json.dumps(recording.metadata["processing"], allow_nan=False)
        buffer.write(f"{PROCESSING_MARK}{history}\n")
    if recording.start_time_s:
        buffer.write("# times count from the start of the recording, which the source file puts at "
                     f"{recording.start_time_s:.9g} s\n")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["time_s", *(
        prefix + (name if unit == "unknown" else f"{name} ({unit})")
        for prefix in prefixes
        for name, unit in zip(recording.channel_names, recording.units, strict=True)
    )])
    for index in range(i0, i1):
        row = signals[index]
        writer.writerow([f"{index / recording.fs:.9f}",
                         *("" if np.isnan(value) else repr(float(value)) for value in row)])
    name = f"{recording.name}_{i0 / recording.fs:g}-{i1 / recording.fs:g}s.csv"
    return Response(buffer.getvalue(), media_type="text/csv", headers=attachment(name))


@router.get("/{recording_id}/export/metadata")
def export_metadata(recording_id: str, services: ServicesDep) -> Response:
    """The complete description of a recording as a JSON file, including its history."""
    description = services.recordings.describe(recording_id)
    return Response(json.dumps(description, indent=2, allow_nan=False, ensure_ascii=False),
                    media_type="application/json",
                    headers=attachment(f"{description['name']}_metadata.json"))
