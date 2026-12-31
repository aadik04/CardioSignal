"""The whole path of a study through the API, judged from outside.

The numbers are taken from the exported files and calculated again without the engine.
"""

import csv
import io
import math
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app

from .conftest import CONTROL, NOISE, wait

METHODS = [
    CONTROL,
    {"label": "Band-pass", "steps": [{"algorithm": "butterworth"}]},
    {"label": "Wavelet", "steps": [{"algorithm": "wavelet"}]},
    {"label": "NLMS", "steps": [{"algorithm": "nlms", "parameters": {"length": 2},
                                 "reference": {"kind": "sinusoid", "frequency_hz": 60}}]},
    {"label": "Quality-aware", "steps": [{"algorithm": "quality_aware"}]},
]


def test_from_a_file_to_a_package(client, wfdb_files):
    before = {path.name: path.read_bytes() for path in wfdb_files.iterdir()}

    # Load, inspect and select.
    recording = client.post("/api/recordings/wfdb/import-path", json={
        "directory": str(wfdb_files), "record": "100", "dataset": "Test set"}).json()
    assert (recording["fs"], recording["dataset"]) == (360, "Test set")
    assert (recording["channels"][0]["name"], recording["channels"][0]["unit"]) == ("MLII", "mV")
    selection = {"recording_id": recording["id"], "channel": 0, "start_s": 2, "end_s": 18}
    view = client.get(f"/api/recordings/{recording['id']}/signal",
                      params={"start_s": 2, "end_s": 18}).json()
    assert (view["fs"], view["unit"], view["t"][0]) == (360, "mV", 2)

    # Noise, all kinds of processing, and quality.
    preview = client.post("/api/analysis/preview", json={
        "selection": selection, "noise": NOISE, "methods": METHODS}).json()
    assert preview["condition"]["reference_kind"] == "original_before_added_noise"
    assert [item["status"] for item in preview["methods"]] == ["completed"] * 5
    quality = client.post("/api/analysis/quality", json={
        "selection": selection, "noise": NOISE}).json()
    assert quality["windows"]

    # Run, repeat and export.
    design = {"name": "Study", "recordings": [selection], "noise_conditions": [NOISE],
              "include_clean_condition": True, "seeds": [1, 2], "methods": METHODS,
              "primary_metric": "snr_improvement_db"}
    assert client.post("/api/experiments/review", json=design).json()["runs"] == 15
    submitted = client.post("/api/experiments", json=design).json()
    experiment = wait(client, submitted["id"])
    assert experiment["status"] == "completed"
    repeated = wait(client, client.post(f"/api/experiments/{experiment['id']}/repeat").json()["id"])
    check = client.get(f"/api/experiments/{repeated['id']}/verification").json()
    assert check["complete"]
    assert check["identical_runs"] == 15
    content = client.get(f"/api/experiments/{experiment['id']}/package.zip",
                         params={"signals": True}).content
    with zipfile.ZipFile(io.BytesIO(content)) as package:
        rows = list(csv.DictReader(io.StringIO(package.read("runs.csv").decode("utf-8-sig"))))
    assert len(rows) == 15

    for index, row in enumerate(client.get(f"/api/experiments/{experiment['id']}/runs").json()):
        data = np.load(io.BytesIO(client.get(
            f"/api/experiments/{experiment['id']}/runs/{index}/signals.npz").content))
        if row["noise_label"] == "No added noise":
            assert data["reference"].size == 0
            assert row["output_metrics"]["rmse"] is None
            assert "clean reference" in row["unavailable"]["rmse"]
            continue
        assert np.array_equal(data["reference"] + data["noise"], data["input"])
        s, y = data["reference"][360:-360], data["output"][360:-360]
        error = (s - s.mean()) - (y - y.mean())
        assert row["output_metrics"]["snr_db"] == pytest.approx(
            10 * math.log10(s.var() / np.mean(error**2)), abs=1e-9)

    assert {path.name: path.read_bytes() for path in wfdb_files.iterdir()} == before


def test_an_internal_error_is_not_mistaken_for_a_missing_backend(settings, monkeypatch):
    def broken(*_):
        raise ZeroDivisionError("defect")

    settings.documentation.mkdir(parents=True)
    monkeypatch.setattr("backend.app.services.recordings.RecordingService.all", broken)
    with TestClient(create_app(settings), base_url="http://localhost",
                    raise_server_exceptions=False) as client:
        response = client.get("/api/recordings")
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "internal_error"
    assert "ZeroDivisionError" in (settings.logs / "backend.log").read_text()
