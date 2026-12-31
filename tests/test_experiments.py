import json
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import wfdb
from pydantic import ValidationError

from research_engine.core import ALGORITHMS, Recording, array_digest
from research_engine.data import generate_ecg, load_wfdb
from research_engine.experiments import (
    CLEAN_LABEL,
    ExperimentConfig,
    build_condition,
    environment,
    run_chain,
    run_experiment,
)

ROOT = Path(__file__).resolve().parents[1]
NOISE = {"label": "mix", "target_snr_db": 5,
         "components": [{"type": "baseline_wander"}, {"type": "powerline"}, {"type": "emg"}]}
CONTROL = {"label": "control", "steps": [{"algorithm": "identity"}]}
FILTER = {"label": "filter", "steps": [{"algorithm": "butterworth"}, {"algorithm": "notch"}]}


def design(**changes):
    return ExperimentConfig(**({
        "name": "test", "recordings": [{"recording_id": "a"}], "noise_conditions": [NOISE],
        "seeds": [1, 2], "methods": [CONTROL, FILTER],
    } | changes))


@pytest.fixture
def provider():
    recordings = {"a": generate_ecg({"seed": 1}), "b": generate_ecg({"seed": 2})}
    measured = generate_ecg({"seed": 3})
    recordings["measured"] = Recording(
        "real", measured.signals, measured.fs, ("II",), ("mV",), "measured", "test",
        measured.annotations)
    return recordings.__getitem__


def test_factorial_design(provider):
    config = design(recordings=[{"recording_id": "a"}, {"recording_id": "b"}],
                    include_clean_condition=True)
    results = list(run_experiment(config, provider))
    assert len(results) == config.run_count() == 2 * (1 + 2) * 2
    assert [r.spec.index for r in results] == list(range(12))
    assert all(r.status == "completed" for r in results)


def test_methods_receive_identical_input(provider):
    results = list(run_experiment(design(), provider))
    assert results[0].input_digest == results[1].input_digest != results[2].input_digest


def test_control_changes_nothing(provider):
    control = next(run_experiment(design(), provider))
    assert control.input_metrics == control.output_metrics
    assert control.input_digest == control.output_digest


def test_repetition_is_bit_identical(provider):
    first, second = (list(run_experiment(design(), provider)) for _ in range(2))
    for a, b in zip(first, second, strict=True):
        assert a.output_digest == b.output_digest
        assert a.output_metrics == b.output_metrics


def test_repetition_is_bit_identical_in_another_process(provider):
    """Rules out hidden state such as hash randomisation or global random generators."""
    script = (
        "import json, sys\n"
        "from research_engine.data import generate_ecg\n"
        "from research_engine.experiments import ExperimentConfig, run_experiment\n"
        "config = ExperimentConfig(**json.loads(sys.argv[1]))\n"
        "runs = run_experiment(config, {'a': generate_ecg({'seed': 1})}.__getitem__)\n"
        "print(json.dumps([r.output_digest for r in runs]))\n"
    )
    config = design()
    done = subprocess.run([sys.executable, "-c", script, config.model_dump_json()], cwd=ROOT,
                          capture_output=True, text=True, check=True)
    assert json.loads(done.stdout) == [r.output_digest for r in run_experiment(config, provider)]


def test_failures_are_recorded_and_do_not_stop_the_batch(provider):
    broken = {"label": "broken",
              "steps": [{"algorithm": "butterworth", "parameters": {"high_hz": 300}}]}
    no_reference = {"label": "lms", "steps": [{"algorithm": "lms"}]}
    results = list(run_experiment(design(methods=[broken, no_reference, CONTROL]), provider))
    assert [r.status for r in results[:3]] == ["failed", "failed", "completed"]
    assert results[0].error["code"] == "invalid_parameter"
    assert results[1].error["code"] == "missing_reference"
    assert not results[0].output_metrics


def test_programming_errors_are_not_hidden(provider, monkeypatch):
    def explode(*_args, **_kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(ALGORITHMS.get("identity"), "_apply", explode)
    with pytest.raises(RuntimeError, match="bug"):
        list(run_experiment(design(), provider))


def test_stop_request(provider):
    seen = []
    for result in run_experiment(design(), provider, should_stop=lambda: len(seen) >= 2):
        seen.append(result)
    assert len(seen) == 2


class TestReferenceRules:
    def kind(self, provider, recording, noise):
        config = design(recordings=[{"recording_id": recording}],
                        noise_conditions=[NOISE] if noise else [], methods=[CONTROL])
        return next(run_experiment(config, provider))

    def test_synthetic(self, provider):
        assert self.kind(provider, "a", True).reference_kind == "synthetic_clean"

    def test_measured_with_added_noise(self, provider):
        result = self.kind(provider, "measured", True)
        assert result.reference_kind == "original_before_added_noise"
        assert result.output_metrics["snr_db"] is not None

    def test_measured_without_noise_has_no_reconstruction_error(self, provider):
        result = self.kind(provider, "measured", False)
        assert result.reference_kind == "none"
        assert result.output_metrics["snr_db"] is None
        assert result.output_metrics["qrs_f1"] == 1.0
        assert result.spec.noise_label == CLEAN_LABEL


class TestConfiguration:
    def test_digest_ignores_names_only(self):
        base = design()
        assert base.digest() == design(name="other", description="x").digest()
        assert base.digest() != design(seeds=[1, 3]).digest()

    def test_round_trip(self):
        config = design()
        assert ExperimentConfig.model_validate_json(config.model_dump_json()).digest() == (
            config.digest())

    @pytest.mark.parametrize("changes", [
        {"seeds": [1, 1]}, {"seeds": []}, {"seeds": [-1]}, {"methods": []},
        {"methods": [CONTROL, CONTROL]}, {"noise_conditions": [NOISE, NOISE]},
        {"recordings": []}, {"seeds": list(range(500)), "methods": [
            {"label": str(i), "steps": CONTROL["steps"]} for i in range(11)]},
        {"noise_conditions": [NOISE | {"label": CLEAN_LABEL}]},
        {"recordings": [{"recording_id": "a", "paired_reference_id": "b"}]},
        {"unknown": 1}, {"evaluation": {"metrics": ["accuracy"]}},
    ])
    def test_invalid(self, changes):
        with pytest.raises(ValidationError):
            design(**changes)


def test_adaptive_method_in_an_experiment(provider):
    method = {"label": "rls", "steps": [{
        "algorithm": "rls", "parameters": {"length": 2}, "reference": {"kind": "sinusoid"}}]}
    hum = {"label": "hum", "target_snr_db": 5, "components": [{"type": "powerline"}]}
    [result] = run_experiment(design(methods=[method], noise_conditions=[hum], seeds=[1]),
                              provider)
    assert result.output_metrics["snr_db"] > result.input_metrics["snr_db"] + 15
    assert not result.uses_privileged_reference


def test_privileged_reference_is_flagged(provider):
    method = {"label": "oracle", "steps": [{
        "algorithm": "nlms", "reference": {"kind": "simulated_sensor"}}]}
    [result] = run_experiment(design(methods=[method], seeds=[1]), provider)
    assert result.uses_privileged_reference
    assert any("not evidence" in text for text in result.warnings)


def test_plugin_works_without_touching_other_code(provider):
    """The shipped template must be a working algorithm once imported."""
    try:
        import research_engine.plugins._template  # noqa: F401
        method = {"label": "average", "steps": [{"algorithm": "moving_average"}]}
        [result] = run_experiment(design(methods=[method], seeds=[1]), provider)
        assert result.status == "completed"
        x = np.arange(100.0)
        y = ALGORITHMS.get("moving_average").process(x, 100.0, {"width_ms": 40}).output
        assert y[5:-5] == pytest.approx(x[5:-5])  # a symmetric mean preserves a ramp
    finally:
        ALGORITHMS.unregister("moving_average")
        sys.modules.pop("research_engine.plugins._template", None)


def test_environment_identifies_the_code():
    details = environment()
    assert len(details["source_digest"]) == 64
    assert details["numpy"] == np.__version__


def test_stress_test_workflow_from_wfdb_files(tmp_path):
    """Ingestion to metrics with files laid out like NSTDB: a clean record, its noisy version."""
    ecg = generate_ecg({"duration_s": 60, "seed": 5})
    clean = ecg.channel(0)
    noisy = clean.copy()
    noisy[7200:14400] += 0.2 * np.random.default_rng(0).standard_normal(7200)
    for name, x in (("118", clean), ("118e06", noisy)):
        wfdb.wrsamp(name, fs=360, units=["mV"], sig_name=["MLII"], p_signal=x[:, None],
                    fmt=["16"], adc_gain=[1000], baseline=[0], write_dir=str(tmp_path))
        beats = ecg.beat_samples()
        wfdb.wrann(name, "atr", beats, symbol=["N"] * beats.size, write_dir=str(tmp_path))
    recordings = {name: load_wfdb(tmp_path, name) for name in ("118", "118e06")}
    config = design(noise_conditions=[], seeds=[1], methods=[CONTROL, FILTER], recordings=[
        {"recording_id": "118e06", "paired_reference_id": "118", "start_s": 20, "end_s": 40}])
    control, filtered = run_experiment(config, recordings.__getitem__)
    assert control.reference_kind == "paired_recording"
    expected = 10 * np.log10(np.var(clean[7560:14040]) / 0.04)
    assert control.output_metrics["snr_db"] == pytest.approx(expected, abs=0.3)
    assert filtered.output_metrics["snr_db"] > control.output_metrics["snr_db"] + 3
    assert filtered.output_metrics["qrs_f1"] is not None


def test_pairing_with_an_offset(ecg):
    """The layout of NSTDB: a wrong baseline, noise in one part, and another level after it."""
    clean = ecg.channel(0)
    noisy = clean - 5.12
    noisy[7200:9000] += 0.2 * np.random.default_rng(0).standard_normal(1800)
    noisy[9000:] -= 1.5
    recordings = {"clean": ecg, "noisy": replace(ecg, signals=noisy[:, None], origin="measured")}

    def paired(start_s, end_s, **evaluation):
        config = design(noise_conditions=[], seeds=[1], methods=[CONTROL], evaluation=evaluation,
                        recordings=[{"recording_id": "noisy", "paired_reference_id": "clean",
                                     "start_s": start_s, "end_s": end_s}])
        condition = build_condition(config.recordings[0], None, 1, recordings.__getitem__)
        return condition.notes[0], next(run_experiment(config, recordings.__getitem__))

    note, quiet = paired(0, 20)
    assert "-5.12 mV" in note
    assert "83.3 % of the recording and 100.0 % of this segment" in note
    assert quiet.output_metrics["snr_db"] is None
    assert quiet.output_metrics["rmse"] == quiet.output_metrics["qrs_rmse"] == 0
    assert paired(0, 20, dc_mode="raw")[1].output_metrics["rmse"] == pytest.approx(5.12)
    note, loud = paired(20, 25)
    assert " 0.0 % of this segment" in note
    assert "level" not in note
    assert loud.output_metrics["rmse"] == pytest.approx(0.2, rel=0.05)
    note, mixed = paired(10, 30)
    assert "75.0 % of this segment" in note
    assert "changes between -6.62 and -5.12 mV" in note
    assert mixed.output_metrics["rmse"] > 0.6  # the step is a real difference from the original


def test_chain_classification(provider):
    selection = design().recordings[0]
    condition = build_condition(selection, None, 1, provider)

    def classify(*steps):
        config = design(methods=[{"label": "m", "steps": list(steps)}])
        return run_chain(condition, config.methods[0]).processing_class

    causal = {"algorithm": "butterworth", "parameters": {"mode": "causal"}}
    assert classify(causal, causal) == "causal"
    assert classify(causal, {"algorithm": "notch"}) == "offline_zero_phase"
    assert classify(causal, {"algorithm": "wavelet"}) == "offline_block"


# Timing, stored signals and the detector's own errors


def test_first_call_costs_are_not_timed(provider, monkeypatch):
    """A method whose first call is slow must not make the first run look slow."""
    import time as clock

    algorithm = ALGORITHMS.get("identity")
    calls = []
    original = algorithm._apply

    def slow_at_first(*args):
        calls.append(1)
        if len(calls) == 1:
            clock.sleep(0.2)
        return original(*args)

    monkeypatch.setattr(algorithm, "_apply", slow_at_first)
    results = list(run_experiment(design(methods=[CONTROL]), provider))
    assert len(calls) >= 3  # one without timing, then both runs
    assert all(r.warmed_up and r.elapsed_s < 0.1 for r in results)


def test_time_counts_the_algorithm_only(provider, monkeypatch):
    import time as clock

    from research_engine.experiments import runner

    evaluate = runner.evaluate

    def slow(*args, **kwargs):
        clock.sleep(0.05)
        return evaluate(*args, **kwargs)

    monkeypatch.setattr(runner, "evaluate", slow)
    [first, *_] = run_experiment(design(methods=[CONTROL], seeds=[1]), provider)
    assert first.elapsed_s < 0.04


def test_every_completed_run_hands_over_its_signals(provider):
    broken = {"label": "broken", "steps": [{"algorithm": "notch",
                                            "parameters": {"frequency_hz": 500}}]}
    kept = []
    results = list(run_experiment(
        design(methods=[CONTROL, broken]), provider,
        keep=lambda condition, result, output: kept.append(
            (result.spec.index, array_digest(condition.signal), array_digest(output)))))
    assert [r.status for r in results] == ["completed", "failed"] * 2
    assert kept == [(r.spec.index, r.input_digest, r.output_digest)
                    for r in results if r.status == "completed"]


def test_detector_errors_on_the_reference_are_reported(provider):
    """Annotations that miss a tenth of the beats make the detector look wrong on any signal."""
    ecg = generate_ecg({"seed": 1, "duration_s": 40})
    beats = ecg.beat_samples()
    fewer = np.delete(beats, slice(5, 40, 10))
    flawed = replace(ecg, annotations=replace(ecg.annotations, samples=fewer,
                                              symbols=("N",) * fewer.size))
    [result] = run_experiment(design(methods=[CONTROL], noise_conditions=[]), lambda _: flawed)
    assert result.detector_metrics["qrs_sensitivity"] == 1
    assert result.detector_metrics["qrs_ppv"] < 0.95
    assert result.detector_metrics == {
        name: result.output_metrics[name] for name in result.detector_metrics}


def test_no_detector_result_without_reference_or_request(provider):
    config = design(recordings=[{"recording_id": "measured"}], noise_conditions=[])
    assert all(r.detector_metrics == {} for r in run_experiment(config, provider))
    config = design(evaluation={"metrics": ["rmse"]})
    assert all(r.detector_metrics == {} for r in run_experiment(config, provider))
