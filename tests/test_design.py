"""Examination of designs before they run, and who counts as independent."""

import numpy as np
import pytest

from research_engine.core import InvalidParameterError, Recording, UnknownComponentError
from research_engine.data import generate_ecg, original_record, stated_noise_level
from research_engine.experiments import (
    ExperimentConfig,
    RecordingSelection,
    build_condition,
    check_storage,
    expected_reference,
    facts_of,
    independent_source,
    noisy_recording,
    processed_recording,
    resolve_design,
    review_design,
    run_experiment,
    settings_as_run,
    source_of,
    stored_bytes,
)
from research_engine.experiments.config import MethodConfig
from research_engine.noise_models import NoiseConfig

EMG = {"label": "emg", "target_snr_db": 5, "components": [{"type": "emg"}]}
CONTROL = {"label": "control", "steps": [{"algorithm": "identity"}]}
LOWPASS = {"label": "low-pass", "steps": [
    {"algorithm": "butterworth", "parameters": {"band": "lowpass", "high_hz": 40}}]}


def design(**changes):
    return ExperimentConfig(**({
        "name": "test", "recordings": [{"recording_id": "a"}], "noise_conditions": [EMG],
        "seeds": [1, 2], "methods": [CONTROL, LOWPASS]} | changes))


@pytest.fixture
def recordings():
    ecg = generate_ecg({"seed": 1, "duration_s": 12})
    other = generate_ecg({"seed": 2, "duration_s": 12, "heart_rate_bpm": 90})
    measured = Recording("real", other.signals, other.fs, ("II",), ("mV",), "measured", "test",
                         other.annotations)
    found = {"a": ecg, "b": other, "measured": measured}
    noise = NoiseConfig(**EMG)
    for name in ("a", "measured"):
        found[f"noisy {name}"] = noisy_recording(
            RecordingSelection(recording_id=name), noise, 7, found.__getitem__)
    found["filtered"] = processed_recording(
        RecordingSelection(recording_id="noisy a"), MethodConfig(**LOWPASS), found.__getitem__)
    return found


@pytest.fixture
def facts(recordings):
    def find(identifier):
        item = recordings.get(identifier)
        return item and (item.name, None, item.digest(), item.metadata)

    known = {}
    for name, item in recordings.items():
        about = facts_of(item, name)
        known[name] = type(about)(**vars(about) | {
            "source": independent_source(item.name, None, item.digest(), item.metadata, find)})
    return known


def kinds(remarks):
    return [remark.kind for remark in remarks]


# Independent sources


@pytest.mark.parametrize(("dataset", "record", "source"), [
    ("nstdb", "118e24", "mitdb 118"), ("nstdb", "118e_6", "mitdb 118"),
    ("nstdb", "119e00", "mitdb 119"), ("nstdb", "em", None),
    ("mitdb", "118", "mitdb 118"), ("mitdb", "201", "mitdb 201 and 202"),
    ("mitdb", "202", "mitdb 201 and 202"), ("mitdb", "my name", None), (None, "118e24", None),
])
def test_known_relations_between_database_records(dataset, record, source):
    assert original_record(dataset, record) == source


def test_stated_levels_of_nstdb():
    assert stated_noise_level("nstdb", "118e24") == 24
    assert stated_noise_level("nstdb", "119e_6") == -6
    assert stated_noise_level("nstdb", "bw") is None
    assert stated_noise_level(None, "118e24") is None


def test_copies_belong_to_their_original(facts):
    assert facts["noisy a"].source == facts["filtered"].source == facts["a"].source
    assert facts["a"].source != facts["b"].source


def test_a_lost_original_is_still_recognised_by_its_digest(recordings):
    about = facts_of(recordings["noisy a"], "x")
    assert about.source == facts_of(recordings["a"], "a").source


def test_the_researcher_has_the_last_word(facts):
    stated = RecordingSelection(recording_id="a", source="person 7")
    other = RecordingSelection(recording_id="b", source="person 7")
    assert source_of(stated, facts["a"]) == source_of(other, facts["b"])


# Complete settings


def test_resolving_names_every_parameter_and_changes_no_result(recordings):
    config = design(methods=[CONTROL, {"label": "n", "steps": [{"algorithm": "notch"}]}])
    full = resolve_design(config)
    assert full.methods[1].steps[0].parameters["quality"] == 30
    assert full.noise_conditions[0].components[0].parameters
    assert config.methods[1].steps[0].parameters == {}
    assert resolve_design(full) == full
    first = [r.output_digest for r in run_experiment(config, recordings.__getitem__)]
    second = [r.output_digest for r in run_experiment(full, recordings.__getitem__)]
    assert first == second


def test_settings_that_can_never_work_are_refused():
    broken = {"label": "typo", "steps": [{"algorithm": "notch", "parameters": {"qualty": 3}}]}
    with pytest.raises(InvalidParameterError, match="typo, step 1"):
        resolve_design(design(methods=[broken]))
    with pytest.raises(UnknownComponentError):
        resolve_design(design(methods=[{"label": "x", "steps": [{"algorithm": "magic"}]}]))


def test_an_old_design_is_completed_from_its_runs():
    """The default of a parameter may have changed since. The runs know what was used."""
    config = design(noise_conditions=[{"label": "em", "components": [{"type": "recorded",
                    "parameters": {"recording_id": "n"}}]}])
    records = [
        {"status": "failed", "method": "control", "noise_label": "em"},
        {"status": "completed", "method": "low-pass", "noise_label": "em",
         "steps": [{"parameters": {"band": "lowpass", "high_hz": 40.0, "order": 9}}],
         "provenance": [{"operation": "add_noise", "components": [
             {"parameters": {"recording_id": "n", "channel": 0, "offset_s": 12.5}}]}]},
    ]
    full = settings_as_run(config, records)
    assert full.methods[1].steps[0].parameters["order"] == 9
    noise = full.noise_conditions[0].components[0].parameters
    # The offset was drawn from the seed. Fixing it would give every seed the same noise.
    assert noise == {"recording_id": "n", "channel": 0}


def test_digests_of_earlier_designs_stay_the_same():
    """The expected value was computed with version 0.4.0 for exactly this design."""
    expected = "864b3120e4166051ad0f4cc11f1f2acdafdddc832003faf386cb98d74a87822e"
    assert design().digest() == expected
    assert design(store_signals=False).digest() == expected
    assert design(primary_metric="rmse").digest() != expected
    assert design(recordings=[{"recording_id": "a", "source": "p"}]).digest() != expected


def test_the_primary_metric_must_be_computed():
    with pytest.raises(ValueError, match="unknown metric"):
        design(primary_metric="beauty")
    with pytest.raises(ValueError, match="not among the selected"):
        design(primary_metric="rmse", evaluation={"metrics": ["snr_db"]})


# Agreement with the runner


@pytest.mark.parametrize(("name", "with_noise"), [
    ("a", False), ("measured", False), ("noisy a", False), ("noisy measured", False),
    ("filtered", False), ("a", True), ("measured", True)])
def test_the_expected_reference_is_the_one_that_is_found(recordings, facts, name, with_noise):
    selection = RecordingSelection(recording_id=name)
    condition = build_condition(selection, NoiseConfig(**EMG) if with_noise else None, 1,
                                recordings.__getitem__)
    assert expected_reference(selection, facts[name], with_noise) == condition.reference_kind


def test_the_expected_size_is_the_real_one(recordings, facts):
    config = design(recordings=[{"recording_id": "a", "end_s": 6}], include_clean_condition=True)
    total, seen = 0, set()

    def keep(condition, result, output):
        nonlocal total
        total += output.nbytes
        if id(condition) not in seen:
            seen.add(id(condition))
            keep.alive.append(condition)
            total += condition.signal.nbytes + condition.reference.nbytes
            if condition.noise:
                total += condition.noise.noise.nbytes
                total += sum(part.nbytes for part in condition.noise.components)

    keep.alive = []
    list(run_experiment(config, recordings.__getitem__, keep=keep))
    assert stored_bytes(config, facts) == total


def test_a_design_that_would_fill_the_disk_is_refused(facts, monkeypatch):
    monkeypatch.setattr("research_engine.experiments.design.MAX_STORED_BYTES", 1000)
    with pytest.raises(InvalidParameterError, match="Switch off storing"):
        check_storage(design(), facts)
    check_storage(design(store_signals=False), facts)
    assert "problem" in kinds(review_design(design(), facts))


# Remarks


def texts(remarks, kind):
    return " ".join(remark.text for remark in remarks if remark.kind == kind)


def test_a_sound_design_has_no_problems(facts):
    remarks = review_design(design(primary_metric="snr_improvement_db"), facts)
    assert "problem" not in kinds(remarks)
    assert "All signals come from one recording" in texts(remarks, "caution")
    assert "synthetic" in texts(remarks, "note")


def test_missing_references_are_announced(facts):
    config = design(recordings=[{"recording_id": "measured"}], noise_conditions=[],
                    primary_metric="rmse")
    remarks = review_design(config, facts)
    assert "RMSE, needs a clean reference" in texts(remarks, "problem")
    assert "will be empty" in texts(remarks, "caution")
    beats = design(recordings=[{"recording_id": "measured"}], noise_conditions=[],
                   primary_metric="qrs_f1", evaluation={"metrics": ["qrs_f1"]})
    assert "problem" not in kinds(review_design(beats, facts))


def test_related_recordings_are_announced(facts):
    config = design(recordings=[{"recording_id": "a"}, {"recording_id": "noisy a"}],
                    noise_conditions=[])
    assert "count as one" in texts(review_design(config, facts), "caution")


def test_foreseeable_failures_are_announced(facts):
    high = {"label": "high", "steps": [{"algorithm": "notch", "parameters":
                                        {"frequency_hz": 400}}]}
    blind = {"label": "blind", "steps": [{"algorithm": "lms"}]}
    text = texts(review_design(design(methods=[high, blind]), facts), "problem")
    assert "Nyquist" in text
    assert "needs a reference input" in text
    text = texts(review_design(design(recordings=[{"recording_id": "filtered"}]), facts), "problem")
    assert "output of an algorithm" in text
    short = design(recordings=[{"recording_id": "a", "end_s": 2}])
    assert "less than one second" in texts(review_design(short, facts), "problem")


def test_announced_failures_are_real_and_others_do_not_occur(recordings, facts):
    """The examination and the runner must agree."""
    cases = {
        "fine": design(), "short": design(recordings=[{"recording_id": "a", "end_s": 2}]),
        "nyquist": design(methods=[{"label": "n", "steps": [
            {"algorithm": "notch", "parameters": {"frequency_hz": 400}}]}]),
        "processed": design(recordings=[{"recording_id": "filtered"}]),
    }
    for name, config in cases.items():
        failed = any(r.status == "failed" for r in run_experiment(config, recordings.__getitem__))
        assert failed == ("problem" in kinds(review_design(config, facts))) == (name != "fine")


def test_mixtures_and_nonlinear_methods(facts):
    mixture = {"label": "mix", "components": [{"type": "emg"}, {"type": "powerline"}]}
    wavelet = {"label": "wave", "steps": [{"algorithm": "wavelet"}]}
    text = texts(review_design(design(noise_conditions=[mixture], methods=[wavelet]), facts),
                 "note")
    assert "present in mixtures only" in text
    text = texts(review_design(design(methods=[wavelet]), facts), "note")
    assert "present in mixtures only" not in text
    assert "leaves the signal unprocessed" in texts(
        review_design(design(methods=[wavelet]), facts), "caution")


def test_facts_describe_the_recording(recordings):
    about = facts_of(recordings["noisy measured"], "x")
    assert about.noise.label == "emg"
    assert about.noise.target_snr_db == 5
    assert about.has_ground_truth
    assert about.has_beats
    assert not np.shares_memory(recordings["a"].signals, recordings["noisy a"].signals)
