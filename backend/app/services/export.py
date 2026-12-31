"""Exports that can be understood without the program that made them.

A package holds the design, the results, the tables, figures and an explanation of every column.
"""

from __future__ import annotations

import csv
import io
import json
import re
import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from research_engine import __version__
from research_engine.core import InvalidParameterError
from research_engine.evaluation import (
    EVIDENCE_CATEGORIES,
    METRICS,
    REFERENCE_EXPLANATIONS,
    evidence_category,
)
from research_engine.experiments import (
    DETECTOR_ROW,
    INPUT_ROW,
    MetricAnalysis,
    RecordingFacts,
    RecordingSelection,
    comparison_rows,
    source_of,
    summary_rows,
)
from research_engine.visualization import summary_figure

DETECTION = tuple(name for name, spec in METRICS.items() if spec.requires == "beats")


def write_table(rows: Sequence[Mapping[str, Any]], columns: Sequence[str]) -> str:
    """CSV with full-precision values. Missing values are empty cells."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, columns, lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


# One row per run


def _band_name(label: str) -> str:
    """``QRS (5-15 Hz)`` becomes ``qrs_5_15_hz``."""
    return re.sub(r"[^a-z0-9.]+", "_", label.lower()).strip("_")


def _noise_columns(run: Mapping[str, Any]) -> dict[str, Any]:
    """Every noise component of a run, and what the method left of each type.

    The residues exist for linear methods only, see :mod:`research_engine.experiments.attribution`.
    """
    step = next((step for step in run.get("provenance", [])
                 if step["operation"] in ("add_noise", "use_stored_noise")), {})
    details, check = step.get("components"), step.get("snr_check")
    achieved = step.get("achieved") or {}
    breakdown = run.get("error_breakdown") or {"distortion_rms": None, "sources": []}
    columns: dict[str, Any] = {
        "achieved_snr_db": check["measured_db"] if check else None,
        "power_snr_db": achieved.get("power_snr_db"),
        "qrs_amplitude_snr_db": achieved.get("qrs_amplitude_snr_db"),
        "noise_types": "+".join(source["type"] for source in breakdown["sources"]) or None,
        "noise_components": json.dumps(details) if details else None,
        "distortion_rms": breakdown["distortion_rms"],
    }
    for source in breakdown["sources"]:
        columns[f"noise_rms_{source['type']}"] = source["input_rms"]
        columns[f"residue_rms_{source['type']}"] = source["output_rms"]
    return columns


def run_table(experiment: Mapping[str, Any], runs: Sequence[Mapping[str, Any]],
              facts: Mapping[str, RecordingFacts]) -> tuple[list[dict[str, Any]], list[str]]:
    """Rows and column names of the table of runs."""
    config = experiment["config"]
    conditions = {item["label"]: item for item in config["noise_conditions"]}
    methods = {item["label"]: item for item in config["methods"]}
    metrics = config["evaluation"]["metrics"] or list(METRICS)
    kinds = sorted({source["type"] for run in runs
                    for source in (run.get("error_breakdown") or {}).get("sources", [])})
    bands = list(dict.fromkeys(_band_name(band["band"]) for run in runs
                               for band in run.get("band_powers") or ()))
    detection = [name for name in metrics if name in DETECTION]
    columns = [
        "experiment_id", "run_index", "started_at", "software_version", "dataset",
        "recording_id", "recording_name", "recording_origin", "independent_source", "channel",
        "start_s", "end_s", "sampling_frequency_hz", "amplitude_unit", "noise_label",
        "target_snr_db", "snr_definition", "achieved_snr_db", "power_snr_db",
        "qrs_amplitude_snr_db", "seed", "method", "algorithms", "algorithm_parameters", "status",
        "error", "reference_kind", "evidence_category", "processing_class",
        "uses_privileged_reference", "noise_types", "noise_components", "distortion_rms",
        *(f"noise_rms_{kind}" for kind in kinds), *(f"residue_rms_{kind}" for kind in kinds),
        *(f"input_{name}" for name in metrics), *(f"output_{name}" for name in metrics),
        *(f"detector_{name}" for name in detection),
        *(f"{part}_power_{band}" for band in bands for part in ("reference", "output")),
        "elapsed_s", "input_digest", "output_digest",
    ]
    rows = []
    for run in runs:
        about = facts[run["recording_id"]]
        condition = conditions.get(run["noise_label"], {})
        scaled = condition.get("level_mode") == "snr"
        steps = run["steps"] or [
            {"algorithm": step["algorithm"], "version": None, "parameters": step["parameters"],
             "reference": step["reference"]} for step in methods[run["method"]]["steps"]]
        channel = run["selection"]["channel"]
        rows.append({
            "experiment_id": experiment["id"],
            "run_index": run["index"],
            "started_at": experiment["started_at"],
            "software_version": experiment["environment"].get("research_engine"),
            "dataset": about.dataset,
            "recording_id": run["recording_id"],
            "recording_name": about.name,
            "recording_origin": about.origin,
            "independent_source": source_of(
                RecordingSelection.model_validate(run["selection"]), about),
            "channel": channel,
            "start_s": run["selection"]["start_s"],
            "end_s": run["selection"]["end_s"],
            "sampling_frequency_hz": about.fs,
            "amplitude_unit": about.units[channel] if channel < len(about.units) else None,
            "noise_label": run["noise_label"],
            "target_snr_db": condition["target_snr_db"] if scaled else None,
            "snr_definition": condition["snr_definition"] if scaled else None,
            "seed": run["seed"],
            "method": run["method"],
            "algorithms": " > ".join(
                step["algorithm"] + (f" {step['version']}" if step["version"] else "")
                for step in steps),
            "algorithm_parameters": json.dumps([
                {"algorithm": step["algorithm"], "parameters": step["parameters"],
                 "reference": step["reference"]} for step in steps]),
            "status": run["status"],
            "error": run["error"]["message"] if run["error"] else None,
            "reference_kind": run["reference_kind"],
            "evidence_category": evidence_category(run["reference_kind"], about.origin)
            if run["reference_kind"] else None,
            "processing_class": run["processing_class"],
            "uses_privileged_reference": run["uses_privileged_reference"],
            **_noise_columns(run),
            **{f"input_{name}": run["input_metrics"].get(name) for name in metrics},
            **{f"output_{name}": run["output_metrics"].get(name) for name in metrics},
            **{f"detector_{name}": (run.get("detector_metrics") or {}).get(name)
               for name in detection},
            **{f"{part}_power_{_band_name(band['band'])}": band[key]
               for band in run.get("band_powers") or ()
               for part, key in (("reference", "reference_power"), ("output", "test_power"))},
            "elapsed_s": run["elapsed_s"],
            "input_digest": run["input_digest"],
            "output_digest": run["output_digest"],
        })
    return rows, columns


# One row per segment that a quality-aware method judged

DECISION_COLUMNS = (
    "run_index", "method", "noise_label", "seed", "recording_name", "step", "algorithm",
    "decision_mode", "segment", "start_s", "end_s", "findings", "undecided", "actions", "reasons",
    "indicators_before", "indicators_after", "limits", "change_rms",
)


def decision_rows(runs: Sequence[Mapping[str, Any]],
                  facts: Mapping[str, RecordingFacts]) -> list[dict[str, Any]]:
    """Every decision of every run. Empty if no method decides anything."""
    rows = []
    for run in runs:
        for number, step in enumerate(run["steps"] or (), 1):
            record = step["diagnostics"].get("decisions")
            if record is None:
                continue
            limits = json.dumps({item["feature"]: item["above"] for rule in record["rules"]
                                 for item in rule["conditions"]})
            for index, segment in enumerate(record["segments"], 1):
                rows.append({
                    "run_index": run["index"], "method": run["method"],
                    "noise_label": run["noise_label"], "seed": run["seed"],
                    "recording_name": facts[run["recording_id"]].name, "step": number,
                    "algorithm": step["algorithm"], "decision_mode": record["mode"],
                    "segment": index, "start_s": segment["start_s"], "end_s": segment["end_s"],
                    "findings": "+".join(segment["findings"]),
                    "undecided": "+".join(segment["undecided"]),
                    "actions": "+".join(segment["actions"]),
                    "reasons": " ".join(segment["reasons"]),
                    "indicators_before": json.dumps(segment["before"]),
                    "indicators_after": json.dumps(segment["after"]),
                    "limits": limits, "change_rms": segment["change_rms"],
                })
    return rows


# Tables of statistics

SUMMARY_COLUMNS = (
    "metric", "metric_name", "unit", "better", "noise_label", "noise_types", "target_snr_db",
    "snr_definition", "evidence_category", "row", "method", "analysis_unit", "n", "mean", "sd",
    "ci_low", "ci_high", "confidence", "median", "q1", "q3", "minimum", "maximum", "runs",
    "failed", "without_value", "processing_class", "uses_privileged_reference", "remark",
)
COMPARISON_COLUMNS = (
    "metric", "noise_label", "evidence_category", "method", "baseline", "unit", "n",
    "mean_difference", "ci_low", "ci_high", "confidence", "effect_size_dz", "shapiro_p",
    "t_test_p", "t_test_p_holm", "wilcoxon_p", "wilcoxon_p_holm", "correction", "notes",
)


def summary_table(analyses: Sequence[MetricAnalysis]) -> str:
    return write_table(summary_rows(analyses), SUMMARY_COLUMNS)


def comparison_table(analyses: Sequence[MetricAnalysis]) -> str:
    return write_table(comparison_rows(analyses), COMPARISON_COLUMNS)


# Explanation of the columns

_RUN_COLUMNS = {
    "experiment_id": ("", "Identifier of the experiment."),
    "run_index": ("", "Position of the run in the design, from 0."),
    "started_at": ("UTC", "Start of the experiment in ISO 8601."),
    "software_version": ("", "Version of the research engine."),
    "dataset": ("", "Database that the recording was imported from, if stated."),
    "recording_id": ("", "Identifier of the recording in the project."),
    "recording_name": ("", "Name of the recording."),
    "recording_origin": ("", "synthetic: generated. measured: recorded from a person."),
    "independent_source": ("", "Person or original recording. Rows that share it are not "
                               "independent of each other."),
    "channel": ("", "Channel, from 0."),
    "start_s": ("s", "Start of the segment."),
    "end_s": ("s", "End of the segment. Empty: end of the recording."),
    "sampling_frequency_hz": ("Hz", "Sampling frequency."),
    "amplitude_unit": ("", "Unit of the signal and of all values in signal units."),
    "noise_label": ("", "Name of the noise condition."),
    "target_snr_db": ("dB", "Requested SNR of the input."),
    "snr_definition": ("", "Definition of the requested SNR: power (variances) or qrs_amplitude "
                           "(as in NSTDB). They differ by several dB."),
    "achieved_snr_db": ("dB", "SNR measured on the noisy signal minus the clean one, by the "
                              "definition and over the part that the target refers to."),
    "power_snr_db": ("dB", "SNR of the whole segment by the power definition. The column "
                           "input_snr_db covers the evaluation window only."),
    "qrs_amplitude_snr_db": ("dB", "SNR of the whole segment by the QRS-amplitude definition."),
    "seed": ("", "Random seed of the noise."),
    "method": ("", "Name of the method."),
    "algorithms": ("", "Algorithms and versions in the order of application."),
    "algorithm_parameters": ("JSON", "All parameters of every step, defaults included."),
    "status": ("", "completed or failed."),
    "error": ("", "Why a run failed."),
    "reference_kind": ("", "What served as clean reference: "
                       + "; ".join(f"{key}: {text}"
                                   for key, text in REFERENCE_EXPLANATIONS.items())),
    "evidence_category": ("", "; ".join(f"{key}: category {item['number']}, {item['name']}"
                                        for key, item in EVIDENCE_CATEGORIES.items())),
    "processing_class": ("", "causal: could run in real time. offline_zero_phase and "
                             "offline_block: need the whole recording."),
    "uses_privileged_reference": ("", "The method saw a signal derived from the injected noise, "
                                      "which no real recording offers. Its result is optimistic."),
    "noise_types": ("", "Noise models in the input."),
    "noise_components": ("JSON", "Every component: type, model version, parameters, timing and "
                                 "level."),
    "distortion_rms": ("signal unit", "RMS of what the method does to the signal without noise. "
                                      "Linear methods only."),
    "elapsed_s": ("s", "Time of the computation inside the algorithms. Data access, noise, "
                       "reference inputs and metrics are not included."),
    "input_digest": ("SHA-256", "Digest of the input samples."),
    "output_digest": ("SHA-256", "Digest of the output samples."),
}
_SUMMARY_COLUMNS = {
    "metric": ("", "Identifier of the metric."),
    "metric_name": ("", "Name of the metric."),
    "unit": ("", "Unit of the values."),
    "better": ("", "Direction that is better: higher, lower or closer to zero."),
    "noise_label": ("", "Name of the noise condition."),
    "noise_types": ("", "Noise models in the condition."),
    "target_snr_db": ("dB", "Requested SNR of the input."),
    "snr_definition": ("", "Definition of the requested SNR."),
    "evidence_category": _RUN_COLUMNS["evidence_category"],
    "row": ("", f"method: a method. input: the signal before processing ('{INPUT_ROW}'). "
                f"detector: '{DETECTOR_ROW}'."),
    "method": ("", "Name of the method."),
    "analysis_unit": ("", "recording: n counts independent recordings, after averaging over seeds "
                          "and segments. seed: n counts noise seeds on one recording, and the "
                          "statistics do not generalise."),
    "n": ("", "Number of units."),
    "mean": ("", "Mean over units."),
    "sd": ("", "Sample standard deviation (n - 1)."),
    "ci_low": ("", "Lower end of the Student t confidence interval of the mean."),
    "ci_high": ("", "Upper end of the interval."),
    "confidence": ("", "Confidence level of the interval."),
    "median": ("", "Median over units."),
    "q1": ("", "First quartile, linear interpolation."),
    "q3": ("", "Third quartile. The interquartile range is q3 - q1."),
    "minimum": ("", "Smallest value."),
    "maximum": ("", "Largest value."),
    "runs": ("", "Runs behind the row, before averaging."),
    "failed": ("", "Runs that failed."),
    "without_value": ("", "Completed runs in which the metric does not exist."),
    "processing_class": _RUN_COLUMNS["processing_class"],
    "uses_privileged_reference": _RUN_COLUMNS["uses_privileged_reference"],
    "remark": ("", "Why values are missing."),
}
_COMPARISON_COLUMNS = {
    "metric": ("", "Identifier of the metric."),
    "noise_label": ("", "Name of the noise condition."),
    "evidence_category": _RUN_COLUMNS["evidence_category"],
    "method": ("", "Method that is compared."),
    "baseline": ("", "Method that it is compared with."),
    "unit": ("", "Analysis unit, as in the summary."),
    "n": ("", "Pairs of units. Only runs with the identical input form a pair."),
    "mean_difference": ("", "Mean of method minus baseline."),
    "ci_low": ("", "Lower end of its Student t confidence interval."),
    "ci_high": ("", "Upper end of the interval."),
    "confidence": ("", "Confidence level of the interval."),
    "effect_size_dz": ("", "Mean difference divided by its standard deviation."),
    "shapiro_p": ("", "Shapiro-Wilk test of the differences for normality."),
    "t_test_p": ("", "Two-sided paired t-test."),
    "t_test_p_holm": ("", "The same after Holm correction."),
    "wilcoxon_p": ("", "Two-sided Wilcoxon signed-rank test."),
    "wilcoxon_p_holm": ("", "The same after Holm correction."),
    "correction": ("", "What the correction covers: the methods within one condition, or all "
                       "comparisons of the metric. Never several metrics."),
    "notes": ("", "Limits of the comparison."),
}

_DECISION_COLUMNS = {
    "run_index": _RUN_COLUMNS["run_index"],
    "method": _RUN_COLUMNS["method"],
    "noise_label": _RUN_COLUMNS["noise_label"],
    "seed": _RUN_COLUMNS["seed"],
    "recording_name": _RUN_COLUMNS["recording_name"],
    "step": ("", "Position of the deciding algorithm in the method, from 1."),
    "algorithm": ("", "Identifier of the algorithm."),
    "decision_mode": ("", "rules: processed where the rules say so. always: the same steps "
                          "everywhere, as a control."),
    "segment": ("", "Number of the segment, from 1."),
    "start_s": ("s", "Start of the segment, counted from the start of the processed signal."),
    "end_s": ("s", "End of the segment. Neighbouring segments overlap."),
    "findings": ("", "Rules whose limits are exceeded, joined by +."),
    "undecided": ("", "Rules that need an indicator which is unavailable here."),
    "actions": ("", "Steps that were applied, in this order."),
    "reasons": ("", "The reasons in words, with measured values and limits."),
    "indicators_before": ("JSON", "Quality indicators before the steps."),
    "indicators_after": ("JSON", "The same after the steps. Lower values do not prove that the "
                                 "ECG was preserved."),
    "limits": ("JSON", "Limits of the indicators."),
    "change_rms": ("signal unit", "RMS of output minus input in the segment."),
}


def _explain_run_column(name: str) -> tuple[str, str]:
    if name in _RUN_COLUMNS:
        return _RUN_COLUMNS[name]
    for prefix, subject in (("input_", "Of the input before processing"),
                            ("output_", "Of the output of the method"),
                            ("detector_", "Of the clean reference itself, which shows the errors "
                                          "of the beat detector")):
        metric = METRICS.get(name.removeprefix(prefix)) if name.startswith(prefix) else None
        if metric is not None:
            unit = "signal unit" if metric.unit == "signal" else metric.unit
            return unit, (f"{metric.name}. {subject}. {metric.meaning} "
                          f"Definition: {metric.formula} Caution: {metric.caution}")
    if name.startswith("noise_rms_"):
        return "signal unit", f"RMS of the component '{name[10:]}' in the input."
    if name.startswith("residue_rms_"):
        return "signal unit", (f"RMS of what the method left of the component '{name[12:]}'. "
                               "Linear methods only.")
    if match := re.fullmatch(r"(reference|output)_power_(.+)", name):
        return "signal unit squared", (f"Power of the {match[1]} in the band {match[2]}, from the "
                                       "Welch spectrum of the evaluation window.")
    raise KeyError(name)


def column_guide(run_columns: Sequence[str], decisions: bool = False) -> str:
    """The meaning of every column in the exported tables."""
    rows = [{"file": "runs.csv", "column": name, "unit": unit, "meaning": text}
            for name in run_columns for unit, text in [_explain_run_column(name)]]
    tables = [("summary.csv", SUMMARY_COLUMNS, _SUMMARY_COLUMNS),
              ("comparisons.csv", COMPARISON_COLUMNS, _COMPARISON_COLUMNS)]
    if decisions:
        tables.append(("decisions.csv", DECISION_COLUMNS, _DECISION_COLUMNS))
    for file, columns, texts in tables:
        rows += [{"file": file, "column": name, "unit": texts[name][0], "meaning": texts[name][1]}
                 for name in columns]
    return write_table(rows, ("file", "column", "unit", "meaning"))


# The package


def _overview(experiment: Mapping[str, Any], analyses: Sequence[MetricAnalysis],
              facts: Mapping[str, RecordingFacts], baseline: str | None,
              signals: bool, decisions: bool) -> str:
    config = experiment["config"]
    evaluation = config["evaluation"]
    categories = list(dict.fromkeys(group.category for item in analyses
                                    for group in item.conditions))
    datasets = sorted({item.dataset for item in facts.values() if item.dataset})
    primary = config.get("primary_metric")
    sources = {source_of(RecordingSelection.model_validate(item), facts[item["recording_id"]])
               for item in config["recordings"]}
    offset = ("each signal's own mean is subtracted" if evaluation["dc_mode"] == "remove_mean"
              else "values are compared as they are")
    lines = [
        f"# {experiment['name']}", "",
        *([experiment["description"], ""] if experiment["description"] else []),
        f"Experiment `{experiment['id']}`, exported from CardioSignal {__version__}.", "",
        "CardioSignal is a research and educational tool. It is not a medical device, it has not "
        "been clinically validated, and nothing here is a diagnosis or a treatment "
        "recommendation.", "",
        "## What was done", "",
        f"- Status: {experiment['status']}. Runs: {experiment['finished_runs']} of "
        f"{experiment['total_runs']}, of which {experiment['failed_runs']} failed.",
        f"- Computed from {experiment['started_at']} to {experiment['finished_at']} with version "
        f"{experiment['environment'].get('research_engine')}.",
        f"- Recordings: {len(facts)}, from {len(sources)} independent sources.",
        f"- Primary metric: {METRICS[primary].name if primary else 'none was set beforehand'}.",
        f"- Baseline of the comparisons: {baseline or 'none'}.", "",
        "## What the results can show", "",
        *(f"- Category {EVIDENCE_CATEGORIES[key]['number']}, {EVIDENCE_CATEGORIES[key]['name']}: "
          f"{EVIDENCE_CATEGORIES[key]['explanation']}" for key in categories),
        "- Categories are summarised separately and must not be averaged.",
        "- A smoother signal is not necessarily a more accurate one. No metric alone ranks the "
        "methods.", "",
        "## Conventions", "",
        f"- Excluded at each end of a segment: {evaluation['edge_exclusion_s']:g} s.",
        f"- Constant offset: {offset}.",
        f"- Beats match within {evaluation['qrs_tolerance_ms']:g} ms.",
        "- Seeds and segments are averaged within each independent source first. n counts "
        "sources.",
        "- Empty cells are values that do not exist. The reason is in `results.json` under "
        "`unavailable`, or in the column `remark`.",
        "- Tables use a comma as separator, a point as decimal mark, and UTF-8.", "",
        "## Files", "",
        "| File | Content |", "|---|---|",
        "| `design.json` | The design with all settings. Load it in the Experiment Center, or run "
        "it with `experiments/scripts/run_experiment.py`. |",
        "| `results.json` | Everything that is stored: environment, recordings, definitions of "
        "the metrics, every run. |",
        "| `runs.csv` | One row per run. |",
        "| `summary.csv` | Statistics per metric, condition and method. |",
        "| `comparisons.csv` | Paired comparisons with the baseline. |",
        *(["| `decisions.csv` | What the quality-aware methods decided for every segment, and "
           "why. |"] if decisions else []),
        "| `columns.csv` | Meaning and unit of every column. |",
        "| `figures/` | Figures of the primary metric, or of the SNR improvement. |",
    ]
    if signals:
        lines += [
            "| `signals/` | Full-precision signals. `index.csv` names the files of every run. "
            "Read them with `numpy.load`. |", "",
            "An input file holds `input`, `reference`, `noise`, `noise_components` (one row per "
            "component, named in `noise_component_types`), `beats` (sample positions), `fs` and "
            "`start_s`, as far as they exist. `reference + noise` equals `input` bit for bit "
            "where noise was added."]
    if datasets:
        lines += ["", "## Licence of the data", "",
                  f"Recordings from {', '.join(datasets)} are included in or were used for these "
                  "results. Cite the database, and check its licence before passing on signals."]
    return "\n".join(lines) + "\n"


def _figures(analyses: Sequence[MetricAnalysis], wanted: str, caption: str) -> dict[str, bytes]:
    """Every kind of figure that suits the metric and the design."""
    analysis = next((item for item in analyses if item.metric.id == wanted), None)
    if analysis is None:
        return {}
    found = {}
    for kind in ("points", "bars", "box", "lines", "types"):
        try:
            found[f"figures/{wanted}_{kind}.pdf"] = summary_figure(analysis, kind, caption=caption)
        except InvalidParameterError:
            continue  # The design has no such view, for example only one SNR level.
    return found


def write_package(
    target: Path, *, experiment: Mapping[str, Any], runs: Sequence[Mapping[str, Any]],
    facts: Mapping[str, RecordingFacts], analyses: Sequence[MetricAnalysis],
    baseline: str | None, design: str, results: str, signals: Mapping[str, Path] | None,
    signal_index: Sequence[Mapping[str, Any]] = (),
) -> None:
    """Write the ZIP archive. ``signals`` maps names in the archive to stored files."""
    rows, columns = run_table(experiment, runs, facts)
    decisions = decision_rows(runs, facts)
    primary = experiment["config"].get("primary_metric") or "snr_improvement_db"
    # A fixed time stamp keeps repeated exports of the same results identical.
    stamp = (2026, 1, 1, 0, 0, 0)
    texts: dict[str, str | bytes] = {
        "README.md": _overview(experiment, analyses, facts, baseline, signals is not None,
                               bool(decisions)),
        "design.json": design,
        "results.json": results,
        "runs.csv": write_table(rows, columns),
        "summary.csv": summary_table(analyses),
        "comparisons.csv": comparison_table(analyses),
        **({"decisions.csv": write_table(decisions, DECISION_COLUMNS)} if decisions else {}),
        "columns.csv": column_guide(columns, bool(decisions)),
        **_figures(analyses, primary, f"Experiment {experiment['id']}."),
    }
    if signals is not None:
        texts["signals/index.csv"] = write_table(
            signal_index, ("run_index", "method", "noise_label", "seed", "recording_name",
                           "input_file", "output_file"))
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in texts.items():
            archive.writestr(zipfile.ZipInfo(name, stamp), content,
                             compress_type=zipfile.ZIP_DEFLATED)
        for name, path in (signals or {}).items():
            # Noisy numbers hardly compress, so the signals are stored as they are.
            with (path.open("rb") as source,
                  archive.open(zipfile.ZipInfo(name, stamp), "w", force_zip64=True) as sink):
                while block := source.read(1 << 20):
                    sink.write(block)
