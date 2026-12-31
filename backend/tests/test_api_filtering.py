"""The Filtering Laboratory through the API: response, comparison, saved results, exports."""

import csv
import io
import json

import numpy as np
import pytest

from .conftest import CONTROL, FILTER, NOISE

FAMILIES = ["butterworth", "chebyshev1", "chebyshev2", "elliptic", "bessel", "fir", "notch"]
WAVELET = {"label": "Wavelet", "steps": [{"algorithm": "wavelet"}]}


def respond(client, *steps, fs=360, label="x"):
    return client.post("/api/analysis/response",
                       json={"fs": fs, "methods": [{"label": label, "steps": list(steps)}]})


def save(client, source, method=FILTER, **changes):
    body = {"selection": {"recording_id": source["id"], "start_s": 2, "end_s": 14},
            "method": method, "noise": NOISE, "seed": 3} | changes
    return client.post("/api/recordings/processed", json=body)


def exported(client, recording, **params):
    text = client.get(f"/api/recordings/{recording['id']}/export", params=params).text
    rows = [line.split(",") for line in text.splitlines() if not line.startswith("#")]
    return text, np.array([[float(cell) for cell in row[1:]] for row in rows[1:]]).T


@pytest.mark.parametrize("name", FAMILIES)
@pytest.mark.parametrize("mode", ["causal", "zero_phase"])
def test_response_of_every_family(client, name, mode):
    [body] = respond(client, {"algorithm": name, "parameters": {"mode": mode}}).json()
    assert body["available"]
    assert 0 < min(body["f"]) < max(body["f"]) < 180
    assert len(body["f"]) == len(body["magnitude_db"]) == len(body["phase_deg"])
    [design] = body["designs"]
    assert design["passes"] == (1 if mode == "causal" else 2)
    assert design["marks"]
    if mode == "zero_phase":
        assert {value for value in body["phase_deg"] if value is not None} == {0}
        assert body["qrs_delay_ms"] == 0
    else:
        assert body["qrs_delay_ms"] != 0


def test_response_errors_and_absence(client):
    [body] = respond(client, {"algorithm": "wavelet"}).json()
    assert not body["available"]
    assert "signal-dependent" in body["reason"]
    # One impossible method must not hide the others, so the reason takes the place of a curve.
    [refused] = respond(client, {"algorithm": "butterworth"}, fs=60).json()
    assert not refused["available"]
    assert "Nyquist" in refused["reason"]


def test_comparison_uses_one_input(client, recording):
    body = client.post("/api/analysis/preview", json={
        "selection": {"recording_id": recording["id"]}, "noise": NOISE,
        "methods": [CONTROL, FILTER, WAVELET], "view": {"max_points": 50000}}).json()
    control, filtered, wavelet = body["methods"]
    assert control["input_metrics"] == filtered["input_metrics"] == wavelet["input_metrics"]
    signal = np.array(body["condition"]["signal"]["y"])
    for method in (control, filtered, wavelet):
        parts = np.array(method["output"]["y"]) + np.array(method["removed"]["y"])
        assert parts == pytest.approx(signal, abs=2e-6)
    assert not any(control["removed"]["y"])
    assert filtered["error_breakdown"]["available"]
    assert not wavelet["error_breakdown"]["available"]
    assert filtered["average_beat"]["beats"] > 10
    assert filtered["output_metrics"]["snr_improvement_db"] == pytest.approx(
        filtered["output_metrics"]["snr_db"] - filtered["input_metrics"]["snr_db"])


def test_no_reference_metrics_without_a_reference(client, wfdb_files):
    files = [("files", (path.name, path.read_bytes())) for path in sorted(wfdb_files.iterdir())]
    [measured] = client.post("/api/recordings/wfdb", files=files).json()
    [method] = client.post("/api/analysis/preview", json={
        "selection": {"recording_id": measured["id"]}, "methods": [FILTER]}).json()["methods"]
    for name in ("snr_db", "snr_improvement_db", "rmse", "mae", "prd_percent", "pearson_r",
                 "edge_rmse", "t_amplitude_change_percent", "st_level_change"):
        assert method["output_metrics"][name] is None
        assert "reference" in method["unavailable"][name]
    assert method["residual"] is None
    assert method["error_breakdown"] is None
    assert method["average_beat"] is None
    assert method["output_metrics"]["qrs_f1"] is not None


class TestSavedResults:
    def test_workflow(self, client, recording, settings):
        source = settings.processed / f"{recording['id']}.npz"
        before = source.read_bytes()
        saved = save(client, recording, name="My result")
        assert saved.status_code == 201, saved.text
        saved = saved.json()
        assert source.read_bytes() == before
        assert saved["name"] == "My result"
        assert saved["is_processed"]
        assert not saved["has_ground_truth"]
        assert saved["created_at"]
        history = saved["metadata"]["processing"]
        assert history["source_recording_id"] == recording["id"]
        assert history["source_digest"] == recording["digest"]
        assert history["processing_class"] == "offline_zero_phase"
        assert [step["algorithm"] for step in history["steps"]] == ["butterworth", "notch"]
        assert {"scipy", "numpy", "PyWavelets"} <= set(history["environment"])
        # The same filter in the laboratory gives the same samples.
        [method] = client.post("/api/analysis/preview", json={
            "selection": {"recording_id": recording["id"], "start_s": 2, "end_s": 14},
            "noise": NOISE, "seed": 3, "methods": [FILTER],
            "view": {"max_points": 50000}}).json()["methods"]
        _, (samples,) = exported(client, saved)
        assert samples == pytest.approx(np.array(method["output"]["y"]), abs=1e-6)
        assert history["evaluation"]["output_metrics"] == method["output_metrics"]

    def test_every_operation_creates_a_new_result(self, client, recording):
        first, second = save(client, recording).json(), save(client, recording).json()
        assert first["id"] != second["id"]
        assert first["digest"] == second["digest"]

    def test_result_is_not_a_clean_reference(self, client, recording):
        saved = save(client, recording, noise=None).json()
        body = client.post("/api/analysis/preview", json={
            "selection": {"recording_id": saved["id"]}, "methods": [CONTROL]}).json()
        assert body["condition"]["reference_kind"] == "none"
        assert body["methods"][0]["output_metrics"]["snr_db"] is None
        refused = client.post("/api/analysis/preview", json={
            "selection": {"recording_id": saved["id"]}, "methods": [CONTROL],
            "noise": {"components": [{"type": "gaussian"}]}})
        assert refused.status_code == 422
        assert "output of an algorithm" in refused.json()["error"]["message"]

    def test_exports_carry_the_history(self, client, recording):
        saved = save(client, recording).json()
        answer = client.get(f"/api/recordings/{saved['id']}/export/metadata")
        assert "attachment" in answer.headers["content-disposition"]
        assert json.loads(answer.text)["metadata"] == saved["metadata"]
        text, (samples,) = exported(client, saved)
        again = client.post("/api/recordings/csv", files={"file": ("again.csv", text)}).json()
        assert again["is_processed"]
        assert again["metadata"]["processing"] == saved["metadata"]["processing"]
        assert np.array_equal(exported(client, again)[1][0], samples)

    def test_failed_filter_stores_nothing(self, client, recording):
        count = len(client.get("/api/recordings").json())
        bad = {"label": "bad", "steps": [{"algorithm": "butterworth",
                                          "parameters": {"high_hz": 500}}]}
        answer = save(client, recording, method=bad)
        assert answer.status_code == 422
        assert "Nyquist" in answer.json()["error"]["message"]
        assert len(client.get("/api/recordings").json()) == count


class TestNoiseProvenance:
    def rows(self, client, experiment):
        text = client.get(f"/api/experiments/{experiment['id']}/export.csv").text
        return list(csv.DictReader(io.StringIO(text)))

    def test_table_lists_every_component(self, client, recording, run):
        experiment = run(recording["id"], methods=[FILTER, WAVELET], include_clean_condition=True)
        rows = self.rows(client, experiment)
        noisy = [row for row in rows if row["noise_types"]]
        assert len(noisy) == 4
        for row in noisy:
            assert row["noise_types"] == "baseline_wander+powerline+emg"
            details = json.loads(row["noise_components"])
            assert [item["type"] for item in details] == row["noise_types"].split("+")
            assert details[1]["parameters"]["frequency_hz"] == 60
            assert float(row["noise_rms_powerline"]) > 0
            linear = row["method"] == "Butterworth"
            assert bool(row["residue_rms_powerline"]) == linear
            assert bool(row["distortion_rms"]) == linear
        linear = next(row for row in noisy if row["method"] == "Butterworth")
        assert float(linear["residue_rms_powerline"]) < 0.1 * float(linear["noise_rms_powerline"])
        clean = [row for row in rows if not row["noise_types"]]
        assert clean
        assert all(not row["noise_rms_emg"] and not row["distortion_rms"] for row in clean)

    def test_signal_file_holds_every_component(self, client, recording, run):
        experiment = run(recording["id"])
        content = client.get(f"/api/experiments/{experiment['id']}/runs/0/signals.npz").content
        data = np.load(io.BytesIO(content), allow_pickle=False)
        assert list(data["noise_component_types"]) == ["baseline_wander", "powerline", "emg"]
        assert data["noise_components"].sum(axis=0) == pytest.approx(data["noise"], abs=1e-12)

    def test_noise_stored_with_a_recording_keeps_its_types(self, client, recording, run):
        noisy = client.post("/api/recordings/noisy", json={
            "selection": {"recording_id": recording["id"]}, "noise": NOISE, "seed": 2}).json()
        experiment = run(noisy["id"], noise_conditions=[], include_clean_condition=True, seeds=[1])
        assert experiment["status"] == "completed", experiment
        for row in self.rows(client, experiment):
            assert row["noise_types"] == "baseline_wander+powerline+emg"


def test_repetition_ignores_metrics_that_the_older_run_did_not_have(client, recording, run,
                                                                   settings):
    """An experiment of an earlier version must still count as reproduced."""
    from backend.app.services import experiments
    first = run(recording["id"])
    service = client.app.state.services.experiments
    original = service._store.runs

    def old_runs(identifier, *args):
        runs = original(identifier, *args)
        if identifier == first["id"]:
            for item in runs:
                item["output_metrics"].pop("st_level_change")
        return runs

    assert experiments is not None
    second = client.post(f"/api/experiments/{first['id']}/repeat").json()
    from .conftest import wait
    wait(client, second["id"])
    service._store.runs = old_runs
    report = client.get(f"/api/experiments/{second['id']}/verification").json()
    assert report["identical_runs"] == report["compared_runs"] == 4
