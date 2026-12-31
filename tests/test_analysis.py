"""Summaries of runs, checked against values worked out by hand."""

import pytest

from research_engine.core import InvalidParameterError
from research_engine.experiments import (
    ExperimentConfig,
    RecordingFacts,
    analyse,
    available_metrics,
    comparison_rows,
    condition_info,
    summary_rows,
)
from research_engine.experiments.design import ContainedNoise
from research_engine.visualization import summary_figure, summary_figures

A = {"label": "A", "steps": [{"algorithm": "identity"}]}
B = {"label": "B", "steps": [{"algorithm": "butterworth"}]}


def noise(label, level, *types):
    return {"label": label, "target_snr_db": level, "components": [{"type": t} for t in types]}


def config(*recordings, conditions=(), **changes):
    return ExperimentConfig(**({
        "name": "t", "recordings": [{"recording_id": r} for r in recordings],
        "noise_conditions": list(conditions) or [noise("n", 5, "emg")], "methods": [A, B],
        "seeds": [1, 2]} | changes))


def about(name, source=None, origin="measured", units=("mV",), noise=None):
    return RecordingFacts(name, name, 100.0, 3000, origin, units=units, source=source or name,
                          noise=noise)


def run(recording, seed, method, value, label="n", kind="original_before_added_noise", **more):
    return {
        "recording_id": recording, "seed": seed, "method": method, "noise_label": label,
        "selection": {"recording_id": recording, "channel": 0, "start_s": 0.0, "end_s": 15.0},
        "status": "completed", "reference_kind": kind, "processing_class": "causal",
        "uses_privileged_reference": False, "output_metrics": {"rmse": value, "snr_db": value},
        "input_metrics": {"rmse": 9.0, "snr_db": 5.0}, "unavailable": {}, "elapsed_s": 0.002,
        "warmed_up": True} | more


def one(records, design, facts, metric="rmse", **options):
    [result] = analyse(records, design, facts, [metric], **options)
    return result


def test_seeds_are_averaged_within_a_recording():
    """x: 1 and 3, mean 2. y: 6 and 8, mean 7. Over recordings: 4.5, SD 5 / sqrt 2."""
    records = [run("x", 1, "A", 1.0), run("x", 2, "A", 3.0),
               run("y", 1, "A", 6.0), run("y", 2, "A", 8.0)]
    result = one(records, config("x", "y"), {"x": about("x"), "y": about("y")})
    [group] = result.conditions
    summary = group.methods[0].summary
    assert group.unit == "recording"
    assert (summary.n, summary.mean) == (2, 4.5)
    assert summary.sd == pytest.approx(5 / 2**0.5)
    assert [(v.unit, v.value) for v in group.methods[0].values] == [("x", 2.0), ("y", 7.0)]
    assert group.input.mean == 9.0
    assert group.methods[1].summary is None


def test_files_from_one_person_count_once():
    records = [run("x", 1, "A", 1.0), run("y", 1, "A", 3.0), run("z", 1, "A", 10.0)]
    facts = {"x": about("x", "p"), "y": about("y", "p"), "z": about("z")}
    [group] = one(records, config("x", "y", "z"), facts).conditions
    assert group.methods[0].summary.n == 2
    assert group.methods[0].summary.mean == 6.0  # (2 + 10) / 2, not 14 / 3
    assert group.methods[0].values[0].unit == "x, y"
    # Two files of one person are a single recording in the statistics.
    [group] = one(records[:2], config("x", "y"), facts).conditions
    assert group.unit == "seed"


def test_a_stated_source_takes_precedence():
    records = [run("x", 1, "A", 1.0), run("y", 1, "A", 3.0)]
    for record in records:
        record["selection"]["source"] = "same"
    [group] = one(records, config("x", "y"), {"x": about("x"), "y": about("y")}).conditions
    assert group.unit == "seed"


def test_categories_of_evidence_are_not_mixed():
    records = [run("x", 1, "A", 1.0, kind="synthetic_clean"), run("y", 1, "A", 3.0)]
    facts = {"x": about("x", origin="synthetic"), "y": about("y")}
    result = one(records, config("x", "y"), facts)
    assert [(g.category, g.methods[0].summary.mean) for g in result.conditions] == [
        ("synthetic", 1.0), ("controlled", 3.0)]
    assert "kept apart" in " ".join(result.notes)


def test_failed_runs_stay_in_the_group_of_their_input():
    records = [run("x", 1, "A", 1.0),
               run("x", 1, "B", None, status="failed", reference_kind=None, output_metrics={})]
    [group] = one(records, config("x"), {"x": about("x")}).conditions
    assert (group.methods[1].runs, group.methods[1].failed) == (1, 1)


def test_different_units_are_not_averaged():
    records = [run("x", 1, "A", 1.0), run("y", 1, "A", 900.0)]
    facts = {"x": about("x"), "y": about("y", units=("uV",))}
    [group] = one(records, config("x", "y"), facts).conditions
    assert group.methods[0].summary is None
    assert "different amplitude units" in group.unavailable
    # A ratio has no unit and can be averaged.
    [group] = one(records, config("x", "y"), facts, "snr_db").conditions
    assert group.methods[0].summary.n == 2


def test_only_identical_inputs_are_compared():
    """B failed for seed 2. Its mean of 4 must not be compared with A's mean of 6 (2 and 10)."""
    records = [run("x", 1, "A", 2.0), run("x", 2, "A", 10.0), run("x", 1, "B", 4.0),
               run("y", 1, "A", 1.0), run("y", 1, "B", 2.0)]
    [group] = one(records, config("x", "y"), {"x": about("x"), "y": about("y")},
                  baseline="A").conditions
    [comparison] = group.comparisons
    assert comparison.mean_difference == 1.5  # (4 - 2) and (2 - 1)
    assert "left out because one of the methods has no result there: 1" in comparison.notes[-1]


def test_holm_covers_what_was_asked_for():
    conditions = [noise("n", 5, "emg"), noise("m", 0, "emg")]
    values = {"n": (1.0, 1.4, 0.8, 1.2), "m": (1.0, 3.0, -0.5, 2.0)}
    records = [record for label, differences in values.items()
               for name, difference in zip("wxyz", differences, strict=True)
               for record in (run(name, 1, "A", 0.0, label), run(name, 1, "B", difference, label))]
    facts = {name: about(name) for name in "wxyz"}
    design = config(*"wxyz", conditions=conditions)
    separate = one(records, design, facts, baseline="A")
    together = one(records, design, facts, baseline="A", correction="all")
    p = [g.comparisons[0].t_test_p for g in separate.conditions]
    assert [g.comparisons[0].t_test_p_holm for g in separate.conditions] == p
    small, large = sorted(p)
    assert sorted(g.comparisons[0].t_test_p_holm for g in together.conditions) == pytest.approx(
        [2 * small, max(2 * small, large)])


def test_filters_apply_before_the_statistics():
    records = [run(r, 1, m, v) for r, m, v in
               (("x", "A", 1.0), ("x", "B", 2.0), ("y", "A", 5.0), ("y", "B", 9.0))]
    design, facts = config("x", "y"), {"x": about("x"), "y": about("y")}
    [group] = one(records, design, facts, recordings=["y"], methods=["B"]).conditions
    assert [(m.method, m.summary.mean) for m in group.methods] == [("B", 9.0)]
    # The baseline is needed for the comparison and stays visible.
    [group] = one(records, design, facts, methods=["B"], baseline="A").conditions
    assert [m.method for m in group.methods] == ["A", "B"]
    assert one(records, design, facts, conditions=["other"]).conditions == []


@pytest.mark.parametrize("options", [{"methods": ["C"]}, {"baseline": "C"},
                                     {"recordings": ["unknown"]}])
def test_unknown_selections_are_refused(options):
    with pytest.raises(InvalidParameterError):
        one([run("x", 1, "A", 1.0)], config("x"), {"x": about("x")}, **options)
    with pytest.raises(InvalidParameterError, match="Unknown metric"):
        one([run("x", 1, "A", 1.0)], config("x"), {"x": about("x")}, "beauty")


def test_processing_time():
    """2 ms for 15 s of signal are 8 ms per minute."""
    records = [run("x", 1, "A", 1.0)]
    facts = {"x": about("x")}
    result = one(records, config("x"), facts, "processing_time_ms", baseline="A")
    assert result.conditions[0].methods[0].summary.mean == 2.0
    assert result.conditions[0].comparisons == []
    assert result.notes == ["Where only one independent recording is included, the statistics "
                            "describe noise realisations and do not generalise to other "
                            "recordings."]
    per_minute = one(records, config("x"), facts, "processing_time_per_minute_ms")
    assert per_minute.conditions[0].methods[0].summary.mean == pytest.approx(8.0)
    del records[0]["warmed_up"]
    assert "without a warm-up" in " ".join(one(records, config("x"), facts,
                                               "processing_time_ms").notes)


def test_parts_of_the_error():
    parts = {"available": True, "reason": None, "distortion_rms": 0.1, "sources": [
        {"type": "emg", "name": "Muscle", "input_rms": 0.5, "output_rms": 0.2}]}
    refused = {"available": False, "reason": "not linear", "distortion_rms": None, "sources": [
        {"type": "emg", "name": "Muscle", "input_rms": 0.5, "output_rms": None}]}
    records = [run("x", 1, "A", 1.0, error_breakdown=parts),
               run("x", 1, "B", 1.0, error_breakdown=refused)]
    assert {"distortion_rms", "residue_rms_emg", "processing_time_ms"} <= set(
        available_metrics(records))
    [group] = one(records, config("x"), {"x": about("x")}, "residue_rms_emg").conditions
    assert group.methods[0].summary.mean == 0.2
    assert group.input.mean == 0.5
    assert group.methods[1].summary is None
    assert group.methods[1].reasons == ["not linear"]


def test_the_detector_is_shown_next_to_the_methods():
    records = [run("x", 1, "A", 1.0, output_metrics={"qrs_f1": 0.7},
                   detector_metrics={"qrs_f1": 0.9})]
    result = one(records, config("x"), {"x": about("x")}, "qrs_f1")
    assert result.conditions[0].detector.mean == 0.9
    assert "judges the detector" in " ".join(result.notes)


def test_conditions_that_differ_only_in_their_level_form_a_series():
    design = config("x", conditions=[
        noise("a", 0, "emg"), noise("b", 10, "emg"), noise("c", 0, "powerline"),
        {"label": "d", "target_snr_db": 0, "components": [
            {"type": "emg", "parameters": {"low_hz": 30}}]},
        {"label": "e", "level_mode": "amplitude", "components": [{"type": "emg"}]}])
    infos = condition_info(design)
    assert infos["a"].series == infos["b"].series
    assert len({infos[name].series for name in "acd"}) == 3
    assert infos["e"].series is None
    assert infos["e"].target_snr_db is None


def test_noise_that_came_with_the_recording_is_named():
    """Records with different noise must not be averaged as 'No added noise'."""
    facts = {name: about(name, "118", noise=ContainedNoise(f"{level} dB", ("recorded",), level,
                                                           "qrs_amplitude"))
             for name, level in (("x", 24.0), ("y", 6.0))}
    records = [run(name, 1, "A", 1.0, "No added noise", "paired_recording") for name in "xy"]
    result = one(records, config("x", "y"), facts)
    assert [g.noise_label for g in result.conditions] == ["24.0 dB", "6.0 dB"]
    assert result.conditions[0].condition.series == result.conditions[1].condition.series


def test_flat_tables_hold_every_row():
    records = [run(r, s, m, v) for r in "xy" for s in (1, 2) for m, v in (("A", 1.0), ("B", 2.0))]
    analyses = analyse(records, config("x", "y"), {"x": about("x"), "y": about("y")},
                       ["rmse", "snr_db"], baseline="A")
    rows = summary_rows(analyses)
    assert [(r["metric"], r["row"], r["method"], r["mean"]) for r in rows[:3]] == [
        ("rmse", "input", "Unprocessed input", 9.0), ("rmse", "method", "A", 1.0),
        ("rmse", "method", "B", 2.0)]
    assert rows[0]["unit"] == "mV"
    assert len(comparison_rows(analyses)) == 2


# Figures


@pytest.fixture
def study():
    conditions = [noise(f"{kind} {level}", level, kind) for kind in ("emg", "powerline")
                  for level in (0, 10)]
    names = [f"r{i}" for i in range(6)]
    records = [run(name, 1, method, i + shift + level / 5, f"{kind} {level}")
               for i, name in enumerate(names) for kind in ("emg", "powerline")
               for level in (0, 10) for method, shift in (("A", 0.0), ("B", 2.0))]
    return records, config(*names, conditions=conditions), {name: about(name) for name in names}


@pytest.mark.parametrize("kind", ["points", "bars", "box", "lines", "types"])
def test_every_kind_of_figure(study, kind):
    analysis = one(*study)
    figure = summary_figure(analysis, kind, file_format="svg")
    assert figure.startswith(b"<?xml")
    assert summary_figure(analysis, kind) == summary_figure(analysis, kind)


def test_misleading_figures_are_refused(study):
    with pytest.raises(InvalidParameterError, match="length of a bar"):
        summary_figure(one(*study, "snr_db"), "bars")
    [single] = analyse(*study, ["rmse"], conditions=["emg 0"])
    for kind in ("lines", "types"):
        with pytest.raises(InvalidParameterError, match="needs"):
            summary_figure(single, kind)
    with pytest.raises(InvalidParameterError, match="no values"):
        summary_figure(one(*study, "processing_time_ms", conditions=["none"]), "points")


@pytest.mark.parametrize("letter", ["m", "a"])
@pytest.mark.parametrize("panels", [1, 4])
@pytest.mark.filterwarnings("error::UserWarning")  # Matplotlib only warns if nothing fits.
def test_long_method_names_do_not_squeeze_the_panels(letter, panels):
    def size(name):
        labels = [f"n{i}" for i in range(panels)]
        design = config("x", "y", conditions=[noise(label, 5, "emg") for label in labels], methods=[
            {"label": label, "steps": [{"algorithm": "identity"}]} for label in ("A", name)])
        records = [run(recording, 1, method, value, label=label) for label in labels
                   for recording in "xy" for method, value in (("A", 1.0), (name, 2.0))]
        result = one(records, design, {name: about(name) for name in "xy"})
        figure, axes = summary_figures._per_condition(
            result, result.conditions, ["A", name], "points")
        for axis in axes:
            summary_figures.style(axis)
        figure.draw_without_rendering()
        box = axes[0].get_position()
        return box.width * figure.get_figwidth(), box.height * figure.get_figheight()

    usual, (width, height) = size("a name of usual length"), size(letter * 100)
    assert width > 1
    assert height > 0.75 * usual[1]
