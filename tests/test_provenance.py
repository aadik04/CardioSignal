"""Error split by noise type, stored noise components, and filtered recordings with a history."""

import json

import numpy as np
import pytest

from research_engine.core import (
    GroundTruth,
    InvalidParameterError,
    InvalidSignalError,
    array_digest,
)
from research_engine.data import PROCESSING_MARK, load_csv
from research_engine.evaluation import EvaluationConfig
from research_engine.experiments import (
    MethodConfig,
    RecordingSelection,
    attribute_error,
    build_condition,
    noisy_recording,
    process_and_evaluate,
    processed_recording,
    run_chain,
)
from research_engine.noise_models import NoiseConfig

TYPES = ["baseline_wander", "powerline", "emg", "electrode_motion", "gaussian"]
MIXED = NoiseConfig(target_snr_db=3.0, components=[{"type": kind} for kind in TYPES])
SELECTION = RecordingSelection(recording_id="a", start_s=2.0, end_s=28.0)
BANDPASS = MethodConfig(label="Band-pass", steps=[{"algorithm": "butterworth"}])
EVALUATION = EvaluationConfig(edge_exclusion_s=2.0)


def method(*names, **parameters):
    return MethodConfig(label="+".join(names),
                        steps=[{"algorithm": name, "parameters": parameters} for name in names])


def attribute(recording, chosen, noise=MIXED):
    condition = build_condition(SELECTION, noise, 4, {"a": recording}.__getitem__)
    chain, report = process_and_evaluate(condition, chosen, EVALUATION)
    return condition, chain, report, attribute_error(condition, chosen, chain, EVALUATION)


class TestAttribution:
    def test_parts_add_up_to_the_error(self, ecg):
        """Rebuild the error from separately filtered parts, independently of the module."""
        condition, chain, report, split = attribute(ecg, method("butterworth", "notch"))
        assert split["available"]
        assert [item["type"] for item in split["sources"]] == TYPES
        window = slice(720, condition.signal.size - 720)

        def filtered(x):
            from dataclasses import replace
            return run_chain(replace(condition, signal=x), method("butterworth", "notch")).output

        parts = [filtered(condition.original) - condition.original,
                 *(filtered(part) for part in condition.noise.components)]
        assert sum(parts) == pytest.approx(chain.output - condition.original, abs=1e-10)
        assert np.std(sum(parts)[window]) == pytest.approx(report.values["rmse"], rel=1e-9)
        assert split["distortion_rms"] == pytest.approx(np.std(parts[0][window]))
        for item, part, before in zip(split["sources"], parts[1:], condition.noise.components,
                                      strict=True):
            assert item["output_rms"] == pytest.approx(np.std(part[window]))
            assert item["input_rms"] == pytest.approx(np.std(before[window]))

    def test_each_filter_is_credited_for_its_own_noise(self, ecg):
        def reductions(chosen):
            split = attribute(ecg, chosen)[3]
            return {item["type"]: item["reduction_db"] for item in split["sources"]}

        notch = reductions(method("notch"))
        assert notch["powerline"] > 60
        assert abs(notch["baseline_wander"]) < 0.01
        high = reductions(method("butterworth", band="highpass", low_hz=0.5))
        assert high["baseline_wander"] > 10
        assert abs(high["emg"]) < 0.5
        low = reductions(method("butterworth", band="lowpass", high_hz=30.0))
        assert low["emg"] > 6 > 1 > abs(low["baseline_wander"])

    def test_no_processing_changes_nothing(self, ecg):
        split = attribute(ecg, method("identity"))[3]
        assert split["distortion_rms"] == 0
        assert all(item["reduction_db"] == 0 for item in split["sources"])

    def test_equal_types_are_taken_together(self, ecg):
        noise = NoiseConfig(target_snr_db=3.0, components=[{"type": "emg"}, {"type": "powerline"},
                                                           {"type": "emg"}])
        condition, _, _, split = attribute(ecg, BANDPASS, noise)
        assert [item["type"] for item in split["sources"]] == ["emg", "powerline"]
        both = condition.noise.components[0] + condition.noise.components[2]
        assert split["sources"][0]["input_rms"] == pytest.approx(np.std(both[720:-720]))

    def test_nonlinear_methods_are_refused_but_the_input_stays_known(self, ecg):
        split = attribute(ecg, method("butterworth", "wavelet"))[3]
        assert not split["available"]
        assert "not linear" in split["reason"]
        assert split["distortion_rms"] is None
        assert all(item["output_rms"] is None and item["input_rms"] > 0
                   for item in split["sources"])

    def test_without_added_noise_there_is_nothing_to_split(self, ecg):
        assert attribute(ecg, BANDPASS, None)[3] is None

    def test_wrong_linearity_claim_is_noticed(self, ecg, monkeypatch):
        from research_engine.core import ALGORITHMS
        monkeypatch.setattr(type(ALGORITHMS.get("wavelet")), "linear", True)
        split = attribute(ecg, method("wavelet"))[3]
        assert not split["available"]
        assert "do not add up" in split["reason"]


class TestStoredComponents:
    def test_components_survive_and_are_used_again(self, ecg):
        noisy = noisy_recording(SELECTION, MIXED, 4, {"a": ecg}.__getitem__)
        direct = build_condition(SELECTION, MIXED, 4, {"a": ecg}.__getitem__)
        assert len(noisy.ground_truth.components) == 5
        for stored, made in zip(noisy.ground_truth.components, direct.noise.components,
                                strict=True):
            assert np.array_equal(stored[:, 0], made)
        part = build_condition(RecordingSelection(recording_id="b", start_s=5.0, end_s=15.0), None,
                               1, {"b": noisy}.__getitem__)
        assert [item["type"] for item in part.noise.details] == TYPES
        assert np.array_equal(part.noise.components[2], direct.noise.components[2][1800:5400])
        assert part.noise.details[2]["rms_amplitude"] == pytest.approx(
            np.sqrt(np.mean(part.noise.components[2] ** 2)))
        assert part.provenance[-1]["operation"] == "use_stored_noise"

    def test_inconsistent_components_are_refused(self):
        clean, noise = np.zeros((10, 1)), np.ones((10, 1))
        GroundTruth(clean, noise, (noise * 0.25, noise * 0.75))
        with pytest.raises(InvalidSignalError, match="add up"):
            GroundTruth(clean, noise, (noise * 0.25, noise * 0.7))
        with pytest.raises(InvalidSignalError, match="shape"):
            GroundTruth(clean, noise, (np.ones(10),))

    def test_recordings_without_components_still_work(self, ecg):
        """As stored by version 0.3.0: only the sum is known."""
        from dataclasses import replace
        noisy = noisy_recording(SELECTION, MIXED, 4, {"a": ecg}.__getitem__)
        truth = noisy.ground_truth
        old = replace(noisy, ground_truth=GroundTruth(truth.clean, truth.noise))
        condition = build_condition(RecordingSelection(recording_id="b"), None, 1,
                                    {"b": old}.__getitem__)
        assert [item["type"] for item in condition.noise.details] == ["stored"]
        assert old.digest() == noisy.digest()


class TestProcessedRecording:
    def make(self, ecg, noise=MIXED, chosen=BANDPASS):
        return processed_recording(SELECTION, chosen, {"a": ecg}.__getitem__, noise=noise, seed=4,
                                   evaluation=EVALUATION)

    def test_history_is_enough_to_repeat_it(self, ecg):
        before = ecg.digest()
        result = self.make(ecg)
        history = json.loads(json.dumps(result.metadata["processing"], allow_nan=False))
        assert ecg.digest() == before == history["source_digest"]
        condition = build_condition(
            RecordingSelection(**history["selection"]), NoiseConfig(**history["noise"]),
            history["seed"], {"a": ecg}.__getitem__)
        assert array_digest(condition.signal) == history["input_digest"]
        again = run_chain(condition, MethodConfig(**history["method"])).output
        assert np.array_equal(again, result.channel(0))
        assert array_digest(again) == history["output_digest"]
        [step] = history["steps"]
        assert step["parameters"]["order"] == 4  # defaults are written out
        assert step["processing_class"] == history["processing_class"] == "offline_zero_phase"
        assert history["environment"]["scipy"]
        assert history["warnings"] == list(result.warnings)[-len(history["warnings"]):]
        assert [item["type"] for item in history["noise_components"]] == TYPES

    def test_output_never_serves_as_clean_reference(self, ecg):
        result = self.make(ecg, noise=None)
        assert result.is_processed
        assert result.ground_truth is None
        recordings = {"a": ecg, "p": result}.__getitem__
        alone = build_condition(RecordingSelection(recording_id="p"), None, 1, recordings)
        assert alone.reference is None
        assert alone.reference_kind == "none"
        assert any("output of an algorithm" in note for note in alone.notes)
        _, report = process_and_evaluate(alone, BANDPASS, EVALUATION)
        assert report.values["rmse"] is None
        same = RecordingSelection(recording_id="a", paired_reference_id="p")
        with pytest.raises(InvalidParameterError, match="output of an algorithm"):
            build_condition(same, None, 1, recordings)

    def test_added_noise_does_not_turn_the_output_into_a_reference(self, ecg):
        """Otherwise the filter that made the recording would be judged against itself."""
        provider = {"p": self.make(ecg, noise=None)}.__getitem__
        selection = RecordingSelection(recording_id="p")
        with pytest.raises(InvalidParameterError, match="output of an algorithm"):
            build_condition(selection, MIXED, 1, provider)
        with pytest.raises(InvalidParameterError, match="output of an algorithm"):
            noisy_recording(selection, MIXED, 1, provider)
        with pytest.raises(InvalidParameterError, match="output of an algorithm"):
            processed_recording(selection, BANDPASS, provider, noise=MIXED, seed=1,
                                evaluation=EVALUATION)
        # Without noise it can be filtered again. There is still no reference.
        again = processed_recording(selection, BANDPASS, provider, evaluation=EVALUATION, seed=1,
                                    noise=None)
        assert again.metadata["processing"]["evaluation"]["reference_kind"] == "none"

    def test_annotations_move_with_the_segment(self, ecg):
        result = self.make(ecg)
        beats = ecg.beat_samples()
        expected = beats[(beats >= 720) & (beats < 10080)] - 720
        assert np.array_equal(result.beat_samples(), expected)

    def test_privileged_reference_is_recorded(self, ecg):
        sensor = MethodConfig(label="NLMS", steps=[{
            "algorithm": "nlms", "parameters": {"length": 8},
            "reference": {"kind": "simulated_sensor"}}])
        history = self.make(ecg, chosen=sensor).metadata["processing"]
        assert history["uses_privileged_reference"]
        assert history["processing_class"] == "causal"

    def test_csv_keeps_the_mark(self):
        mark = f"{PROCESSING_MARK}{json.dumps({'method': {'label': 'x'}})}\n"
        rows = "time_s,ECG\n" + "\n".join(f"{n / 100},{n % 7}" for n in range(500))
        loaded = load_csv((mark + "# origin: synthetic\n" + rows).encode(), name="filtered")
        assert loaded.is_processed
        assert loaded.metadata["processing"]["method"]["label"] == "x"
        damaged = load_csv(f"{PROCESSING_MARK}{{broken\n{rows}".encode(), name="filtered")
        assert damaged.is_processed
        assert not load_csv(rows.encode(), name="plain").is_processed
