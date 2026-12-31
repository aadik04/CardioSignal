"""Review of designs, analysis, stored signals and export packages."""

import csv
import io
import json
import zipfile
from collections import defaultdict

import numpy as np
import pytest

from research_engine.evaluation import METRICS

from .conftest import CONTROL, FILTER, NOISE

WAVELET = {"label": "Wavelet", "steps": [{"algorithm": "wavelet"}]}
LEVELS = [NOISE | {"label": f"mix {level} dB", "target_snr_db": level} for level in (0, 10)]


@pytest.fixture
def study(client, recording, run):
    """Two recordings, two levels, two seeds and three methods."""
    other = client.post("/api/recordings/synthetic", json={
        "parameters": {"duration_s": 20, "seed": 2, "heart_rate_bpm": 95}}).json()
    return run(recording["id"], noise_conditions=LEVELS, methods=[CONTROL, FILTER, WAVELET],
               recordings=[{"recording_id": recording["id"]}, {"recording_id": other["id"]}],
               primary_metric="rmse")


def table(text):
    return list(csv.DictReader(io.StringIO(text)))


def test_review_before_running(client, recording):
    config = {"name": "x", "recordings": [{"recording_id": recording["id"]}],
              "noise_conditions": [NOISE], "seeds": [1, 2], "methods": [FILTER]}
    review = client.post("/api/experiments/review", json=config).json()
    assert (review["runs"], review["sources"]) == (2, 1)
    # 7200 samples: input, reference, noise, three components and one output, for two seeds.
    assert review["stored_bytes"] == 8 * 7200 * 7 * 2
    assert {"kind", "text"} == set(review["remarks"][0])
    assert client.get("/api/experiments").json() == []
    config["store_signals"] = False
    assert client.post("/api/experiments/review", json=config).json()["stored_bytes"] == 0
    config["recordings"] = [{"recording_id": "rec_none"}]
    assert client.post("/api/experiments/review", json=config).status_code == 404


def test_overview_lists_what_can_be_selected(client, study):
    body = client.get(f"/api/experiments/{study['id']}/overview").json()
    assert {"rmse", "processing_time_ms", "residue_rms_emg"} <= {m["id"] for m in body["metrics"]}
    assert [c["target_snr_db"] for c in body["conditions"]] == [0, 10]
    assert body["conditions"][0]["series"] == body["conditions"][1]["series"]
    assert body["categories"]["synthetic"]["number"] == 1
    assert (body["default_baseline"], body["primary_metric"]) == ("Control", "rmse")
    assert body["signals_stored"]


def test_statistics_agree_with_the_table_of_runs(client, study):
    """Worked out again from the exported runs, without the engine."""
    url = f"/api/experiments/{study['id']}"
    groups = defaultdict(lambda: defaultdict(list))
    for row in table(client.get(f"{url}/export.csv").text):
        groups[row["noise_label"], row["method"]][row["independent_source"]].append(
            float(row["output_rmse"]))
    rows = table(client.get(f"{url}/tables/summary.csv", params={"metrics": "rmse"}).text)
    checked = 0
    for row in rows:
        if row["row"] != "method":
            continue
        means = [np.mean(values) for values in groups[row["noise_label"], row["method"]].values()]
        assert int(row["n"]) == len(means) == 2
        assert float(row["mean"]) == pytest.approx(np.mean(means), rel=1e-12)
        assert float(row["sd"]) == pytest.approx(np.std(means, ddof=1), rel=1e-9, abs=1e-15)
        checked += 1
    assert checked == 6


def test_table_and_filters(client, study):
    url = f"/api/experiments/{study['id']}"
    body = client.get(f"{url}/table", params={"metrics": ["rmse", "snr_db"],
                                              "conditions": "mix 0 dB"}).json()
    assert [item["metric"]["id"] for item in body] == ["rmse", "snr_db"]
    [condition] = body[0]["conditions"]
    assert len(condition["methods"]) == 3
    first = study["config"]["recordings"][0]["recording_id"]
    one = client.get(f"{url}/summary", params={
        "metric": "rmse", "recordings": first, "methods": ["Wavelet"], "baseline": "Control",
        "correction": "all"}).json()
    assert [c["unit"] for c in one["conditions"]] == ["seed", "seed"]
    assert [m["method"] for m in one["conditions"][0]["methods"]] == ["Control", "Wavelet"]
    assert one["correction"] == "all"
    for wrong in ({"methods": "?"}, {"recordings": "?"}, {"correction": "?"}, {"confidence": 1}):
        assert client.get(f"{url}/summary",
                          params={"metric": "rmse"} | wrong).status_code == 422


@pytest.mark.parametrize("kind", ["points", "bars", "box", "lines"])
def test_summary_figures(client, study, kind):
    response = client.get(f"/api/experiments/{study['id']}/summary/figure",
                          params={"metric": "rmse", "kind": kind, "format": "svg"})
    assert response.status_code == 200
    assert b"<svg" in response.content


def test_figures_that_mislead_are_refused(client, study):
    url = f"/api/experiments/{study['id']}/summary/figure"
    assert client.get(url, params={"metric": "snr_db", "kind": "bars"}).status_code == 422
    assert client.get(url, params={"metric": "rmse", "kind": "types"}).status_code == 422


def test_runs_carry_their_full_context(client, study):
    rows = table(client.get(f"/api/experiments/{study['id']}/export.csv").text)
    row = rows[1]
    assert row["software_version"]
    assert row["sampling_frequency_hz"] == "360.0"
    assert row["evidence_category"] == "synthetic"
    assert float(row["achieved_snr_db"]) == pytest.approx(0, abs=1e-3)
    assert float(row["power_snr_db"]) == pytest.approx(0, abs=1e-3)
    parameters = json.loads(row["algorithm_parameters"])
    assert parameters[1]["parameters"]["quality"] == 30
    assert row["algorithms"].startswith("butterworth 1")
    assert len(json.loads(row["noise_components"])) == 3
    assert float(row["detector_qrs_f1"]) > 0.9


# Stored signals


def files(settings, experiment):
    return settings.results / experiment["id"] / "signals"


def test_signals_are_stored_and_agree(client, study, settings):
    folder = files(settings, study)
    assert len(list(folder.glob("output_*.npy"))) == study["total_runs"] == 24
    assert len(list(folder.glob("input_*.npz"))) == 8
    archive = np.load(io.BytesIO(
        client.get(f"/api/experiments/{study['id']}/runs/4/signals.npz").content))
    assert archive["read_from_storage"]
    assert archive["identical_to_original_run"]
    assert np.array_equal(archive["reference"] + archive["noise"], archive["input"])
    assert list(archive["noise_component_types"]) == ["baseline_wander", "powerline", "emg"]
    assert (str(archive["method"]), int(archive["seed"]), str(archive["unit"])) == (
        "Butterworth", 2, "mV")


def test_changed_signals_are_noticed(client, study, settings):
    path = files(settings, study) / "output_00001.npy"
    signal = np.load(path)
    signal[100] += 1e-9
    np.save(path, signal)
    url = f"/api/experiments/{study['id']}"
    response = client.get(f"{url}/runs/1/signals.npz")
    assert response.status_code == 409
    assert "checksum" in response.json()["error"]["message"]
    assert client.get(f"{url}/package.zip", params={"signals": True}).status_code == 409


def test_signals_can_be_left_out(client, recording, run, settings):
    experiment = run(recording["id"], store_signals=False)
    assert not files(settings, experiment).exists()
    url = f"/api/experiments/{experiment['id']}"
    archive = np.load(io.BytesIO(client.get(f"{url}/runs/1/signals.npz").content))
    assert not archive["read_from_storage"]
    assert archive["identical_to_original_run"]
    refused = client.get(f"{url}/package.zip", params={"signals": True})
    assert refused.status_code == 409
    assert client.get(f"{url}/package.zip").status_code == 200


# Packages


def package(client, experiment, **options):
    response = client.get(f"/api/experiments/{experiment['id']}/package.zip", params=options)
    assert response.status_code == 200, response.text
    return zipfile.ZipFile(io.BytesIO(response.content))


def test_a_package_explains_itself(client, study):
    archive = package(client, study)
    assert {"README.md", "design.json", "results.json", "runs.csv", "summary.csv",
            "comparisons.csv", "columns.csv", "figures/rmse_lines.pdf"} <= set(archive.namelist())
    read = {name: archive.read(name).decode() for name in archive.namelist()
            if not name.endswith(".pdf")}
    explained = {(row["file"], row["column"]) for row in table(read["columns.csv"])
                 if row["meaning"]}
    for name in ("runs.csv", "summary.csv", "comparisons.csv"):
        header = next(csv.reader(io.StringIO(read[name])))
        assert {(name, column) for column in header} == {
            pair for pair in explained if pair[0] == name}
    assert "not a medical device" in read["README.md"]
    assert "Category 1" in read["README.md"]
    assert "RMSE" in read["README.md"]
    results = json.loads(read["results.json"])
    assert set(results["metric_definitions"]) == set(METRICS)
    assert len(results["runs"]) == 24
    assert len(table(read["comparisons.csv"])) > 0


def test_a_package_lists_every_decision(client, recording, run):
    strategy = {"label": "QA", "steps": [{"algorithm": "quality_aware"}]}
    experiment = run(recording["id"], methods=[strategy, FILTER], seeds=[1])
    archive = package(client, experiment)
    rows = table(archive.read("decisions.csv").decode())
    stored = client.get(f"/api/experiments/{experiment['id']}/runs").json()
    segments = next(item for item in stored if item["method"] == "QA")["steps"][0][
        "diagnostics"]["decisions"]["segments"]
    assert [json.loads(row["indicators_before"]) for row in rows] == [
        item["before"] for item in segments]
    assert {row["method"] for row in rows} == {"QA"}
    explained = {row["column"] for row in table(archive.read("columns.csv").decode())
                 if row["file"] == "decisions.csv" and row["meaning"]}
    assert explained == set(rows[0])
    assert "decisions.csv" in archive.read("README.md").decode()


def test_a_package_with_signals_reproduces_a_metric(client, study):
    """RMSE from the files alone, with the conventions that the README states."""
    archive = package(client, study, signals=True)
    index = {row["run_index"]: row for row in
             table(archive.read("signals/index.csv").decode())}
    assert len(index) == 24
    for run in table(archive.read("runs.csv").decode())[:6]:
        entry = index[run["run_index"]]
        inputs = np.load(io.BytesIO(archive.read(f"signals/{entry['input_file']}")))
        output = np.load(io.BytesIO(archive.read(f"signals/{entry['output_file']}")))
        edge = int(inputs["fs"])
        reference, output = inputs["reference"][edge:-edge], output[edge:-edge]
        error = (reference - reference.mean()) - (output - output.mean())
        assert np.sqrt(np.mean(error**2)) == pytest.approx(float(run["output_rmse"]), abs=1e-14)


def test_repeated_packages_are_identical(client, study):
    first, second = package(client, study), package(client, study)
    assert first.namelist() == second.namelist()
    assert all(first.read(name) == second.read(name) for name in first.namelist())


def test_a_package_design_can_be_loaded_again(client, study):
    document = json.loads(package(client, study).read("design.json"))
    config = client.post("/api/designs/read", json={"document": document}).json()
    assert config == study["config"]


def test_no_package_of_an_unfinished_experiment(client, recording):
    config = {"name": "long", "recordings": [{"recording_id": recording["id"]}],
              "noise_conditions": [{"label": "n", "components": [{"type": "gaussian"}]}],
              "seeds": list(range(400)), "methods": [FILTER]}
    identifier = client.post("/api/experiments", json=config).json()["id"]
    assert client.get(f"/api/experiments/{identifier}/package.zip").status_code == 409
    client.post(f"/api/experiments/{identifier}/cancel")


def test_real_recordings_without_reference(client, wfdb_files, run):
    """No reference, no errors: only beat detection has values, and the package says why."""
    imported = client.post("/api/recordings/wfdb/import-path", json={
        "directory": str(wfdb_files), "record": "100", "dataset": "mitdb"}).json()
    experiment = run(imported["id"], noise_conditions=[])
    url = f"/api/experiments/{experiment['id']}"
    overview = client.get(f"{url}/overview").json()
    assert list(overview["categories"]) == ["no_reference"]
    assert overview["recordings"][0]["source"] == "mitdb 100"
    summary = client.get(f"{url}/summary", params={"metric": "rmse"}).json()
    method = summary["conditions"][0]["methods"][0]
    assert method["summary"] is None
    assert "clean reference" in method["reasons"][0]
    assert client.get(f"{url}/summary", params={"metric": "qrs_f1"}).json()["conditions"][0][
        "methods"][0]["summary"]["mean"] > 0.9
    readme = package(client, experiment).read("README.md").decode()
    assert "Category 3" in readme
    assert "Licence" in readme
