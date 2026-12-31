import numpy as np
import pytest

from .conftest import CONTROL, FILTER, NOISE


def preview(client, recording, **changes):
    return client.post("/api/analysis/preview", json={
        "selection": {"recording_id": recording["id"]}, "noise": NOISE, "methods": [], **changes})


def test_noise_preview(client, recording):
    body = preview(client, recording).json()["condition"]
    assert body["noise"]["achieved"]["power_snr_db"] == pytest.approx(5)
    assert len(body["noise"]["components"]) == 3
    assert body["reference_kind"] == "synthetic_clean"
    assert body["signal"]["total_samples"] == 7200


def test_methods_and_metrics(client, recording):
    methods = preview(client, recording, methods=[CONTROL, FILTER]).json()["methods"]
    assert methods[0]["output_metrics"] == methods[0]["input_metrics"]
    gain = methods[1]["output_metrics"]["snr_db"] - methods[1]["input_metrics"]["snr_db"]
    assert gain > 5


def test_one_failing_method_does_not_hide_the_others(client, recording):
    adaptive = {"label": "LMS", "steps": [{"algorithm": "lms"}]}
    first, second = preview(client, recording, methods=[adaptive, FILTER]).json()["methods"]
    assert first["status"] == "failed"
    assert first["error"]["code"] == "missing_reference"
    assert second["status"] == "completed"


def test_adaptive_traces(client, recording):
    method = {"label": "RLS", "steps": [{"algorithm": "rls", "parameters": {"length": 2},
                                         "reference": {"kind": "sinusoid"}}]}
    [body] = preview(client, recording, methods=[method]).json()["methods"]
    assert set(body["traces"]) == {"interference_estimate", "error", "weight_norm"}
    assert body["processing_class"] == "causal"


def test_view_does_not_change_the_metrics(client, recording):
    whole = preview(client, recording, methods=[FILTER]).json()
    part = preview(client, recording, methods=[FILTER], view={"start_s": 5, "end_s": 7}).json()
    assert part["methods"][0]["output_metrics"] == whole["methods"][0]["output_metrics"]
    assert part["methods"][0]["output"]["t"][0] == pytest.approx(5)
    assert len(part["methods"][0]["output"]["t"]) == 721


def test_spectrum(client, recording):
    body = client.post("/api/analysis/spectrum", json={
        "selection": {"recording_id": recording["id"], "start_s": 0, "end_s": 10}}).json()
    assert body["psd"]["settings"]["resolution_hz"] == pytest.approx(0.25)
    assert len(body["spectrogram"]["db"]) == len(body["spectrogram"]["f"])
    short = client.post("/api/analysis/spectrum", json={
        "selection": {"recording_id": recording["id"], "start_s": 0, "end_s": 0.2}}).json()
    assert short["spectrogram"] is None
    assert "longer" in short["spectrogram_unavailable"]


def test_frequency_response(client):
    wavelet = {"label": "W", "steps": [{"algorithm": "wavelet"}]}
    invalid = {"label": "X", "steps": [{"algorithm": "notch", "parameters": {"frequency_hz": 999}}]}
    linear, nonlinear, broken = client.post("/api/analysis/response", json={
        "fs": 360, "methods": [FILTER, wavelet, invalid]}).json()
    assert linear["available"]
    assert min(linear["magnitude_db"]) >= -200
    assert "no fixed frequency response" in nonlinear["reason"]
    assert "Nyquist" in broken["reason"]


def test_quality(client, recording):
    noise = NOISE | {"components": [{"type": "emg", "onset_s": 10}]}
    request = {"selection": {"recording_id": recording["id"]}, "noise": noise,
               "config": {"window_s": 5, "step_s": 5}, "snr_threshold_db": 10,
               "rules": [{"feature": "noise_sigma", "operator": "above", "threshold": 0.01}]}
    body = client.post("/api/analysis/quality", json=request).json()
    assert [w["flagged"] for w in body["windows"]] == [False, False, True, True]
    assert body["confusion"]["true_flag"] == 2
    assert body["screening"][0]["auc"] == 1.0
    plain = client.post("/api/analysis/quality", json={
        "selection": {"recording_id": recording["id"]}, "snr_threshold_db": 10})
    assert plain.status_code == 422  # without added noise there is nothing to validate against


def test_quality_score_shows_its_components(client, recording):
    noise = NOISE | {"components": [{"type": "emg", "onset_s": 10}]}
    score = {"components": [
        {"feature": "broadband_ratio", "good": 0, "poor": 0.02, "weight": 3},
        {"feature": "baseline_ratio", "good": 0, "poor": 2}]}
    request = {"selection": {"recording_id": recording["id"]}, "noise": noise,
               "config": {"window_s": 5, "step_s": 5}, "snr_threshold_db": 10, "score": score}
    body = client.post("/api/analysis/quality", json=request).json()
    for window in body["windows"]:
        quality = [min(1, max(0, 1 - window["features"][name] / poor))
                   for name, poor in (("broadband_ratio", 0.02), ("baseline_ratio", 2))]
        assert list(window["score"]["qualities"].values()) == pytest.approx(quality)
        assert window["score"]["value"] == pytest.approx((3 * quality[0] + quality[1]) / 4)
    assert body["score_screening"]["direction"] == "low"
    default = client.get("/api/catalogue").json()["quality_score"]
    answer = client.post("/api/analysis/quality", json=request | {"score": default})
    assert answer.status_code == 200
    unscored = client.post("/api/analysis/quality", json=request | {"score": None}).json()
    assert unscored["windows"][0]["score"] is None


def test_quality_aware_method_explains_itself(client, recording):
    strategy = {"label": "QA", "steps": [{"algorithm": "quality_aware", "parameters": {}}]}
    noise = NOISE | {"components": [{"type": "powerline"}]}
    [method] = preview(client, recording, noise=noise, methods=[strategy]).json()["methods"]
    record = method["steps"][0]["diagnostics"]["decisions"]
    assert record["segments"][0]["actions"] == ["notch"]
    assert "Hz" in record["segments"][0]["reasons"][0]
    assert record["reference"]["used"] is False
    with_sensor = strategy | {"steps": [strategy["steps"][0]
                                        | {"reference": {"kind": "simulated_sensor"}}]}
    [method] = preview(client, recording, noise=noise, methods=[with_sensor]).json()["methods"]
    assert method["uses_privileged_reference"] is True
    reference = method["steps"][0]["reference"]
    assert "Simulated" in reference["setup"]
    assert reference["assumptions"]
    assert reference["examination"]["findings"]


def test_validation_messages_are_readable(client, recording):
    response = preview(client, recording, seed=-1)
    assert response.status_code == 422
    assert "seed" in response.json()["error"]["message"]
    assert preview(client, {"id": "rec_missing"}).status_code == 404


def test_residual_is_output_minus_reference(client, recording):
    body = preview(client, recording, methods=[FILTER], view={"start_s": 5, "end_s": 7}).json()
    [method] = body["methods"]
    reference = np.array(body["condition"]["reference"]["y"])
    expected = np.array(method["output"]["y"]) - reference
    np.testing.assert_allclose(method["residual"]["y"], expected, atol=1e-6)


def test_spectrograms_are_sent_on_request_only(client, recording):
    plain = preview(client, recording, methods=[FILTER]).json()
    assert "signal_spectrogram" not in plain["condition"]
    full = preview(client, recording, methods=[FILTER], view={"spectrograms": True}).json()
    for view in (full["condition"]["signal_spectrogram"],
                 full["condition"]["reference_spectrogram"],
                 full["methods"][0]["output_spectrogram"]):
        gram = view["spectrogram"]
        assert len(gram["db"]) == len(gram["f"])
        assert len(gram["db"][0]) == len(gram["t"])


def test_preview_warns_about_transients_in_the_metrics(client, recording):
    [short] = preview(client, recording, methods=[FILTER],
                      evaluation={"edge_exclusion_s": 0.1}).json()["methods"]
    assert any("to settle" in text for text in short["warnings"])
    [long] = preview(client, recording, methods=[FILTER],
                     evaluation={"edge_exclusion_s": 8}).json()["methods"]
    assert not any("to settle" in text for text in long["warnings"])
