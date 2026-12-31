"""Unusual requests that once led to an internal error or a misleading answer."""

import threading

import numpy as np
import pytest

from backend.app.services import experiments as experiment_service
from backend.tests.conftest import CONTROL, FILTER, NOISE, wait

SYNTHETIC = {"synthetic": {"duration_s": 10}}


def file_with(sources=None, **experiment):
    """A design file for one synthetic recording, with parts replaced."""
    return {"document": {
        "recordings": sources if sources is not None else {"A": SYNTHETIC},
        "experiment": {"name": "d", "recordings": [{"recording_id": "A"}],
                       "methods": [CONTROL]} | experiment}}


@pytest.mark.parametrize("experiment", [
    {"recordings": ["A"]}, {"recordings": 3}, {"recordings": None},
    {"recordings": [{"recording_id": ["A"]}]},
    {"noise_conditions": ["emg"]}, {"noise_conditions": None},
    {"noise_conditions": [{"label": "n", "components": None}]},
    {"noise_conditions": [{"label": "n", "components": [{"type": "emg", "parameters": None}]}]},
])
def test_design_file_with_parts_of_the_wrong_type(client, experiment):
    response = client.post("/api/designs/read", json=file_with(**experiment))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_parameter"
    assert "The design in the file is not valid" in response.json()["error"]["message"]
    assert client.get("/api/recordings").json() == []  # nothing is left behind


@pytest.mark.parametrize("source", [
    {"synthetic": "yes"}, {"synthetic": None}, {"digest": ["a"]}, {"wfdb": 100}, {"csv": None},
    SYNTHETIC | {"name": 5}, {"csv": "a.csv", "fs": True},
])
def test_design_file_with_a_source_of_the_wrong_type(client, source):
    response = client.post("/api/designs/read", json=file_with({"A": source}))
    assert response.status_code == 422
    assert "Recording 'A'" in response.json()["error"]["message"]


def csv(client, unit, name="twin.csv"):
    text = f"ecg [{unit}]\n" + "\n".join(f"{np.sin(n / 9):.6f}" for n in range(2000))
    response = client.post("/api/recordings/csv", files={"file": (name, text.encode())},
                           data={"fs": "100"})
    assert response.status_code == 201, response.text
    return response.json()


def test_design_file_finds_the_recording_with_the_same_unit(client):
    """The same samples were imported twice, because the unit was wrong at first."""
    first, second = csv(client, "mV"), csv(client, "uV")
    assert first["digest"] == second["digest"]
    assert first["id"] != second["id"]
    for recording in (first, second):
        saved = client.post("/api/designs", json={
            "name": recording["id"], "recordings": [{"recording_id": recording["id"]}],
            "methods": [CONTROL]}).json()
        document = client.get(f"/api/designs/{saved['id']}/design.json").json()
        read = client.post("/api/designs/read", json={"document": document})
        assert read.status_code == 200, read.text
        assert read.json()["recordings"][0]["recording_id"] == recording["id"]


@pytest.mark.parametrize("limits", [{"start_s": "nan"}, {"end_s": "inf"}, {"start_s": "-inf"}])
def test_figure_interval_must_be_finite(client, recording, run, limits):
    experiment = run(recording["id"], methods=[CONTROL], seeds=[1])
    path = f"/api/experiments/{experiment['id']}/runs/0/figure"
    assert client.get(path, params=limits).status_code == 422


@pytest.mark.parametrize("name", ["", "   ", "\t\n"])
def test_names_must_not_be_blank(client, recording, name):
    design = {"name": "x", "recordings": [{"recording_id": recording["id"]}],
              "noise_conditions": [NOISE], "methods": [CONTROL]}
    selection = {"recording_id": recording["id"]}
    project = client.get("/api/project").json()
    text = {key: project[key] for key in ("name", "description", "research_question",
                                          "hypothesis", "notes")}
    answers = [
        client.post("/api/recordings/synthetic", json={"name": name}),
        client.post("/api/recordings/noisy",
                    json={"name": name, "selection": selection, "noise": NOISE}),
        client.post("/api/recordings/processed",
                    json={"name": name, "selection": selection, "method": FILTER}),
        client.put("/api/project", json=text | {"name": name}),
        client.put("/api/project", json=text | {"research_question": name}),
        *(client.post(f"/api/{path}", json=design | change)
          for path in ("experiments", "designs")
          for change in ({"name": name}, {"methods": [CONTROL | {"label": name}]},
                         {"noise_conditions": [NOISE | {"label": name}]})),
    ]
    assert [answer.status_code for answer in answers] == [422] * len(answers)


def test_unknown_condition_is_an_error(client, recording, run):
    experiment = run(recording["id"])
    path = f"/api/experiments/{experiment['id']}/summary"
    known = client.get(path, params={"metric": "rmse", "conditions": NOISE["label"]})
    assert len(known.json()["conditions"]) == 1
    unknown = client.get(path, params={"metric": "rmse", "conditions": "mix 5dB"})
    assert unknown.status_code == 422
    assert "mix 5dB" in unknown.json()["error"]["message"]


def test_a_metric_that_is_named_twice_fills_one_column(client, recording, run):
    experiment = run(recording["id"], evaluation={"metrics": ["rmse", "rmse"]}, seeds=[1])
    header = client.get(f"/api/experiments/{experiment['id']}/export.csv").text.splitlines()[0]
    assert header.split(",").count("output_rmse") == 1


def test_waiting_experiment_is_cancelled_at_once(client, recording, monkeypatch):
    """The first experiment is held, so that the second one has to wait."""
    release = threading.Event()
    original = experiment_service.run_experiment

    def held(*args, **kwargs):
        release.wait(20)
        yield from original(*args, **kwargs)

    monkeypatch.setattr(experiment_service, "run_experiment", held)
    config = {"name": "x", "recordings": [{"recording_id": recording["id"]}],
              "methods": [CONTROL]}
    try:
        first, second = (client.post("/api/experiments", json=config).json()["id"]
                         for _ in range(2))
        answer = client.post(f"/api/experiments/{second}/cancel")
        assert answer.json()["status"] == "cancelled"
        assert answer.json()["finished_at"] is not None
        assert client.post(f"/api/experiments/{second}/cancel").status_code == 409
    finally:
        release.set()
    assert wait(client, first)["status"] == "completed"
    after = client.get(f"/api/experiments/{second}").json()
    assert (after["status"], after["started_at"], after["finished_runs"]) == ("cancelled", None, 0)


def test_original_signal_file_with_another_name_is_kept(client, settings):
    header = b"rec 1 100 400\nsamples.dat 16 200 16 0 0 0 0 I\n"
    data = np.arange(400, dtype="<i2").tobytes()
    response = client.post("/api/recordings/wfdb", files=[
        ("files", ("rec.hea", header)), ("files", ("samples.dat", data))])
    assert response.status_code == 201, response.text
    stored = {path.name: path.read_bytes() for path in settings.home.rglob("*")
              if path.is_file() and path.name in ("rec.hea", "samples.dat")}
    assert stored == {"rec.hea": header, "samples.dat": data}


def test_labels_with_formula_signs_do_not_break_figures(client, recording, run):
    experiment = run(recording["id"], seeds=[1], methods=[CONTROL | {"label": r"$\frac{$"}],
                     noise_conditions=[NOISE | {"label": "_$x"}])
    base = f"/api/experiments/{experiment['id']}"
    assert client.get(f"{base}/runs/0/figure", params={"format": "svg"}).status_code == 200
    figure = client.get(f"{base}/summary/figure", params={"metric": "rmse", "format": "svg"})
    assert figure.status_code == 200
    again = client.get(f"{base}/summary/figure", params={"metric": "rmse", "format": "svg"})
    assert figure.content == again.content


def test_csv_keeps_every_bit_of_every_sample(client, recording):
    """Export, import and export again."""
    path = "/api/recordings/{}/export"
    text = client.get(path.format(recording["id"])).content
    copy = client.post("/api/recordings/csv", files={"file": ("copy.csv", text)}).json()
    assert copy["digest"] == recording["digest"]
    assert copy["warnings"] == []
