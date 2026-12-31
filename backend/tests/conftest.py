from __future__ import annotations

import time

import numpy as np
import pytest
import wfdb
from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.settings import Settings
from research_engine.data import generate_ecg

NOISE = {"label": "mix 5 dB", "target_snr_db": 5,
         "components": [{"type": "baseline_wander"}, {"type": "powerline"}, {"type": "emg"}]}
CONTROL = {"label": "Control", "steps": [{"algorithm": "identity"}]}
FILTER = {"label": "Butterworth", "steps": [{"algorithm": "butterworth"}, {"algorithm": "notch"}]}


@pytest.fixture
def settings(tmp_path):
    return Settings(home=tmp_path / "home", documentation=tmp_path / "docs",
                    interface=tmp_path / "dist")


@pytest.fixture
def client(settings):
    settings.documentation.mkdir(parents=True)
    (settings.documentation / "guide.md").write_text("# The guide\n\nText")
    with TestClient(create_app(settings), base_url="http://localhost") as test_client:
        yield test_client


@pytest.fixture
def recording(client):
    response = client.post("/api/recordings/synthetic", json={"parameters": {"duration_s": 20}})
    assert response.status_code == 201
    return response.json()


@pytest.fixture
def wfdb_files(tmp_path):
    """Files of a small WFDB record, as a browser would upload them."""
    folder = tmp_path / "source"
    folder.mkdir()
    ecg = generate_ecg({"duration_s": 20})
    wfdb.wrsamp("100", fs=360, units=["mV"], sig_name=["MLII"], p_signal=np.array(ecg.signals),
                fmt=["16"], adc_gain=[1000], baseline=[0], write_dir=str(folder))
    beats = ecg.beat_samples()
    wfdb.wrann("100", "atr", beats, symbol=["N"] * beats.size, write_dir=str(folder))
    return folder


@pytest.fixture
def run(client):
    """Submit an experiment and wait until it has ended."""

    def submit(recording_id, **changes):
        config = {"name": "test", "recordings": [{"recording_id": recording_id}],
                  "noise_conditions": [NOISE], "seeds": [1, 2], "methods": [CONTROL, FILTER]}
        response = client.post("/api/experiments", json=config | changes)
        assert response.status_code == 202, response.text
        return wait(client, response.json()["id"])

    return submit


def wait(client, experiment_id, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        experiment = client.get(f"/api/experiments/{experiment_id}").json()
        if experiment["status"] not in ("queued", "running"):
            return experiment
        time.sleep(0.02)
    raise AssertionError("the experiment did not end")
