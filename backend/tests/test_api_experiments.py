import csv
import io
import json
import sqlite3

import numpy as np
import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app

from .conftest import CONTROL, FILTER, wait


def test_complete_workflow(client, recording, run, settings):
    experiment = run(recording["id"])
    assert experiment["status"] == "completed"
    assert experiment["finished_runs"] == experiment["total_runs"] == 4
    assert experiment["environment"]["numpy"] == np.__version__
    runs = client.get(f"/api/experiments/{experiment['id']}/runs").json()
    assert [r["index"] for r in runs] == [0, 1, 2, 3]
    assert runs[1]["output_metrics"]["snr_db"] > runs[1]["input_metrics"]["snr_db"]
    assert runs[1]["steps"][0]["version"]
    folder = settings.results / experiment["id"]
    assert {p.name for p in folder.iterdir()} == {
        "design.json", "results.json", "results.csv", "signals"}


def test_exports_agree_with_the_stored_values(client, recording, run):
    identifier = run(recording["id"])["id"]
    runs = client.get(f"/api/experiments/{identifier}/runs").json()
    rows = list(csv.DictReader(io.StringIO(
        client.get(f"/api/experiments/{identifier}/export.csv").text)))
    document = json.loads(client.get(f"/api/experiments/{identifier}/export.json").text)
    assert document["runs"] == runs
    for row, stored in zip(rows, runs, strict=True):
        assert float(row["output_snr_db"]) == stored["output_metrics"]["snr_db"]
        assert float(row["target_snr_db"]) == 5
        assert row["method"] == stored["method"]


def test_repetition_reproduces_bit_for_bit(client, recording, run):
    first = run(recording["id"])
    second = wait(client, client.post(f"/api/experiments/{first['id']}/repeat").json()["id"])
    assert second["id"] != first["id"]
    assert second["parent_id"] == first["id"]
    report = client.get(f"/api/experiments/{second['id']}/verification").json()
    assert report["identical_runs"] == report["compared_runs"] == 4
    assert report["complete"]
    assert report["environment_changes"] == {}
    assert client.get(f"/api/experiments/{first['id']}/verification").status_code == 409


def test_stored_results_cannot_be_changed(client, recording, run, settings):
    identifier = run(recording["id"])["id"]
    db = sqlite3.connect(settings.database)
    for statement in ("UPDATE runs SET result = '{}'", "DELETE FROM runs",
                      "UPDATE experiments SET config = '{}'", "DELETE FROM experiments"):
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(statement)
    db.close()
    assert len(client.get(f"/api/experiments/{identifier}/runs").json()) == 4


def test_failures_are_visible(client, recording, run):
    broken = {"label": "Broken", "steps": [{"algorithm": "notch",
                                            "parameters": {"frequency_hz": 500}}]}
    mixed = run(recording["id"], methods=[CONTROL, broken])
    assert mixed["status"] == "completed_with_failures"
    assert mixed["failed_runs"] == 2
    runs = client.get(f"/api/experiments/{mixed['id']}/runs").json()
    assert "Nyquist" in runs[1]["error"]["message"]
    summary = client.get(f"/api/experiments/{mixed['id']}/summary",
                         params={"metric": "snr_db"}).json()
    assert summary["conditions"][0]["methods"][1]["failed"] == 2
    assert run(recording["id"], methods=[broken])["status"] == "failed"


def test_summary_and_statistics(client, recording, run):
    other = client.post("/api/recordings/synthetic", json={
        "parameters": {"duration_s": 20, "seed": 2}}).json()
    experiment = run(recording["id"], recordings=[{"recording_id": recording["id"]},
                                                  {"recording_id": other["id"]}])
    body = client.get(f"/api/experiments/{experiment['id']}/summary",
                      params={"metric": "snr_db", "baseline": "Control"}).json()
    [condition] = body["conditions"]
    assert condition["unit"] == "recording"
    assert condition["methods"][0]["summary"]["n"] == 2  # two recordings, not four runs
    assert condition["comparisons"][0]["mean_difference"] > 0
    url = f"/api/experiments/{experiment['id']}/summary"
    assert client.get(url, params={"metric": "accuracy"}).status_code == 422
    assert client.get(url, params={"metric": "rmse", "baseline": "?"}).status_code == 422


def test_comparison_recomputes_and_verifies(client, recording, run):
    identifier = run(recording["id"])["id"]
    url = f"/api/experiments/{identifier}/comparison"
    body = client.get(url, params={"run_index": 2}).json()
    assert body["condition"]["seed"] == 2
    assert [m["label"] for m in body["methods"]] == ["Control", "Butterworth"]
    assert all(m["reproduced"] for m in body["methods"])
    one = client.get(url, params={"run_index": 2, "methods": ["Butterworth"]}).json()
    assert len(one["methods"]) == 1
    assert client.get(url, params={"run_index": 99}).status_code == 404


def test_signal_and_figure_export(client, recording, run):
    identifier = run(recording["id"])["id"]
    archive = np.load(io.BytesIO(
        client.get(f"/api/experiments/{identifier}/runs/1/signals.npz").content))
    assert archive["identical_to_original_run"]
    assert archive["reference"] + archive["noise"] == pytest.approx(archive["input"])
    figure = client.get(f"/api/experiments/{identifier}/runs/1/figure",
                        params={"format": "svg", "start_s": 2, "end_s": 8})
    assert figure.headers["content-type"].startswith("image/svg+xml")
    assert b"<svg" in figure.content
    assert client.get(f"/api/experiments/{identifier}/runs/1/figure",
                      params={"start_s": 2, "end_s": 2.1}).status_code == 422


def test_cancellation(client, recording):
    config = {"name": "long", "recordings": [{"recording_id": recording["id"]}],
              "noise_conditions": [{"label": "n", "components": [{"type": "gaussian"}]}],
              "seeds": list(range(400)), "methods": [FILTER]}
    identifier = client.post("/api/experiments", json=config).json()["id"]
    client.post(f"/api/experiments/{identifier}/cancel")
    ended = wait(client, identifier)
    assert ended["status"] == "cancelled"
    assert ended["finished_runs"] < 400
    assert client.post(f"/api/experiments/{identifier}/cancel").status_code == 409


def test_invalid_designs(client, recording):
    base = {"name": "x", "recordings": [{"recording_id": recording["id"]}], "methods": [CONTROL]}
    for change in ({"seeds": [1, 1]}, {"methods": [CONTROL, CONTROL]}, {"typo": 1}):
        assert client.post("/api/experiments", json=base | change).status_code == 422
    missing = base | {"recordings": [{"recording_id": "rec_none"}]}
    assert client.post("/api/experiments", json=missing).status_code == 404
    assert client.get("/api/experiments").json() == []


def test_unfinished_experiments_are_marked_after_a_restart(client, recording, settings):
    store = client.app.state.services.store
    store.add_experiment({
        "id": "exp_lost", "name": "x", "description": "", "created_at": "2026-01-01",
        "parent_id": None, "config": {}, "config_digest": "", "environment": {},
        "total_runs": 5}, {recording["id"]})
    with TestClient(create_app(settings), base_url="http://localhost") as restarted:
        assert restarted.get("/api/experiments/exp_lost").json()["status"] == "interrupted"


def test_programming_errors_fail_the_experiment_loudly(client, recording, run, monkeypatch):
    from research_engine.core import ALGORITHMS

    def explode(*_args, **_kwargs):
        raise RuntimeError("bug in algorithm")

    monkeypatch.setattr(ALGORITHMS.get("identity"), "_apply", explode)
    experiment = run(recording["id"])
    assert experiment["status"] == "failed"
    assert "bug in algorithm" in experiment["error"]
