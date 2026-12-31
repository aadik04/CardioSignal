"""Noisy recordings through the API: storage, the three signals, export and evaluation."""

import json

import numpy as np
import pytest

from .conftest import CONTROL, NOISE

EVERY = {"max_points": 50000}
#: Waveforms for display carry seven significant digits. Exports carry all of them.
DISPLAY = 1e-6


def save(client, source, seed=3, **changes):
    body = {"selection": {"recording_id": source["id"], "start_s": 2, "end_s": 12},
            "noise": NOISE, "seed": seed} | changes
    return client.post("/api/recordings/noisy", json=body)


def samples(client, recording, component="observed", **params):
    response = client.get(f"/api/recordings/{recording['id']}/signal",
                          params=EVERY | {"component": component} | params)
    assert response.status_code == 200, response.text
    body = response.json()
    assert not body["decimated"]
    assert body["component"] == component
    return np.array(body["y"])


def exported(client, recording, **params):
    """The columns of a CSV export in full precision, without the time."""
    text = client.get(f"/api/recordings/{recording['id']}/export", params=params).text
    rows = [line.split(",") for line in text.splitlines() if not line.startswith("#")]
    return np.array([[float(cell) for cell in row[1:]] for row in rows[1:]]).T


@pytest.fixture
def noisy(client, recording):
    response = save(client, recording)
    assert response.status_code == 201, response.text
    return response.json()


def test_complete_workflow(client, recording, noisy):
    """Clean ECG, added noise, inspection of the result, and the SNR from what is served."""
    (original,) = exported(client, recording, start_s=2, end_s=12)
    observed, clean, noise = exported(client, noisy)
    assert np.array_equal(clean, original)
    assert np.array_equal(clean + noise, observed)
    for part, exact in (("observed", observed), ("clean", clean), ("noise", noise)):
        assert samples(client, noisy, part) == pytest.approx(exact, abs=DISPLAY)
    assert 10 * np.log10(np.var(clean) / np.var(observed - clean)) == pytest.approx(5, abs=1e-9)
    check = noisy["metadata"]["added_noise"]["snr_check"]
    assert check["target_db"] == 5
    assert check["measured_db"] == pytest.approx(5, abs=1e-9)


def test_saving_leaves_the_source_unchanged(client, recording, noisy, settings):
    path = settings.processed / f"{recording['id']}.npz"
    before = path.read_bytes()
    assert save(client, recording, seed=9).status_code == 201
    assert path.read_bytes() == before
    assert client.get(f"/api/recordings/{recording['id']}").json()["digest"] == recording["digest"]


def test_the_seed_decides_the_noise(client, recording, noisy):
    again = save(client, recording).json()
    assert again["already_existed"]
    assert again["id"] == noisy["id"]
    other = save(client, recording, seed=4).json()
    assert other["digest"] != noisy["digest"]
    assert np.array_equal(samples(client, other, "clean"), samples(client, noisy, "clean"))


def test_the_description_is_complete(noisy, recording):
    added = noisy["metadata"]["added_noise"]
    assert noisy["has_ground_truth"]
    assert noisy["origin"] == "synthetic"
    assert added["seed"] == 3
    assert added["source_recording_id"] == recording["id"]
    assert added["source_digest"] == recording["digest"]
    assert [c["type"] for c in added["configuration"]["components"]] == [
        "baseline_wander", "powerline", "emg"]
    steps = [step["operation"] for step in noisy["provenance"]]
    assert steps == ["generate_synthetic_ecg", "select_segment", "add_noise"]


def test_the_parts_survive_a_restart(client, noisy):
    before = samples(client, noisy, "noise")
    client.app.state.services.recordings._cache.clear()
    assert np.array_equal(samples(client, noisy, "noise"), before)


def test_export_and_import_keep_the_parts(client, noisy):
    text = client.get(f"/api/recordings/{noisy['id']}/export").text
    header = next(line for line in text.splitlines() if not line.startswith("#"))
    assert header == "time_s,ECG (mV),clean ECG (mV),noise ECG (mV)"
    body = client.post("/api/recordings/csv", files={"file": ("again.csv", text)}).json()
    assert body["has_ground_truth"]
    assert [channel["name"] for channel in body["channels"]] == ["ECG"]
    assert np.array_equal(exported(client, body), exported(client, noisy))


def test_laboratories_use_the_stored_parts(client, noisy):
    request = {"selection": {"recording_id": noisy["id"]}, "seed": 1, "methods": [CONTROL],
               "evaluation": {"edge_exclusion_s": 0}}
    body = client.post("/api/analysis/preview", json=request).json()
    condition = body["condition"]
    assert condition["noise"]["stored"]
    assert condition["noise_label"] == "mix 5 dB, seed 3"
    assert condition["reference_kind"] == "synthetic_clean"
    assert body["methods"][0]["output_metrics"]["snr_db"] == pytest.approx(5, abs=1e-6)
    refused = client.post("/api/analysis/preview", json=request | {"noise": NOISE})
    assert refused.status_code == 422
    assert "already contains" in refused.json()["error"]["message"]


def test_experiments_refuse_noise_on_top(client, noisy, run):
    config = {"name": "x", "recordings": [{"recording_id": noisy["id"]}],
              "noise_conditions": [NOISE], "seeds": [1], "methods": [CONTROL]}
    refused = client.post("/api/experiments", json=config)
    assert refused.status_code == 422
    assert "already contains added noise" in refused.json()["error"]["message"]
    done = run(noisy["id"], noise_conditions=[], evaluation={"edge_exclusion_s": 0})
    metrics = client.get(f"/api/experiments/{done['id']}/runs").json()[0]["input_metrics"]
    assert metrics["snr_db"] == pytest.approx(5, abs=1e-6)


def test_ordinary_recordings_have_no_parts(client, recording):
    response = client.get(f"/api/recordings/{recording['id']}/signal",
                          params={"component": "clean"})
    assert response.status_code == 422
    assert "no stored clean signal" in response.json()["error"]["message"]


def test_components_and_check_in_the_preview(client, recording):
    request = {"selection": {"recording_id": recording["id"]}, "noise": NOISE, "seed": 1,
               "view": {"max_points": 50000, "spectrograms": True}}
    condition = client.post("/api/analysis/preview", json=request).json()["condition"]
    noise = condition["noise"]
    parts = np.array([part["waveform"]["y"] for part in noise["components"]])
    assert parts.shape[0] == 3
    assert parts.sum(axis=0) == pytest.approx(np.array(noise["waveform"]["y"]), abs=DISPLAY)
    assert abs(noise["check"]["deviation_db"]) < 1e-9
    gram = condition["noise_spectrogram"]["spectrogram"]
    assert gram["f"][-1] == condition["fs"] / 2
    single = client.post("/api/analysis/preview", json=request | {
        "noise": NOISE | {"components": [{"type": "emg"}]}}).json()
    assert single["condition"]["noise"]["components"][0]["waveform"] is None


def test_flat_signal(client):
    flat = client.post("/api/recordings/csv", files={"file": ("f.csv", "0\n" * 1000)},
                       data={"fs": "250"}).json()
    assert "constant" in flat["warnings"][0]
    request = {"selection": {"recording_id": flat["id"]}, "noise": NOISE, "seed": 1}
    refused = client.post("/api/analysis/preview", json=request)
    assert refused.status_code == 422
    assert "SNR is undefined" in refused.json()["error"]["message"]
    by_amplitude = client.post("/api/analysis/preview", json=request | {
        "noise": NOISE | {"level_mode": "amplitude"}}).json()["condition"]["noise"]
    assert by_amplitude["achieved"]["power_snr_db"] is None
    assert by_amplitude["check"] is None


def test_descriptions_of_earlier_versions_are_readable(client, recording, settings):
    """Version 0.2.0 stored neither warnings nor the start time nor the ground-truth flag."""
    service = client.app.state.services.recordings
    store = service._store
    old = {key: value for key, value in service.describe(recording["id"]).items()
           if key not in ("warnings", "start_time_s", "has_ground_truth")}
    store._write("UPDATE recordings SET description = ? WHERE id = ?",
                 (json.dumps(old), recording["id"]))
    service._cache.clear()
    body = client.get(f"/api/recordings/{recording['id']}").json()
    assert body["has_ground_truth"] is False
    assert body["warnings"] == []
    assert samples(client, recording).size == 7200


def test_finished_experiments_have_their_files(client, recording, run, settings):
    """The files used to follow the status, so a finished experiment could lack them."""
    for index in range(10):
        done = run(recording["id"], name=f"race {index}", seeds=[index])
        folder = settings.results / done["id"]
        assert {path.name for path in folder.iterdir()} == {
                "design.json", "results.json", "results.csv", "signals"}
        stored = json.loads((folder / "results.json").read_text())["experiment"]
        assert (stored["status"], stored["finished_at"]) == ("completed", done["finished_at"])
