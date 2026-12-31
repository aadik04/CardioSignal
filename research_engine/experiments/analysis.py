"""Summaries of finished experiments: grouping, statistics and comparison tables.

The functions work on *records*, the documents that describe single runs in ``results.json``. An
analysis can therefore be repeated from an exported file alone.

Three rules decide what may be averaged:

* Runs are grouped by noise condition **and** by category of evidence. A synthetic signal, a real
  recording with added noise and a real recording without a reference answer different questions.
* Within a group the independent source is the unit, not the file and not the noise seed.
* Values in signal units are not averaged over recordings with different units.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from ..core import InvalidParameterError, segment_bounds
from ..evaluation import (
    EVIDENCE_CATEGORIES,
    METRICS,
    TIMING,
    MetricSpec,
    Observation,
    PairedComparison,
    Summary,
    compare_to_baseline,
    error_part_metrics,
    evidence_category,
    summarise,
)
from ..evaluation.statistics import analysis_unit, correct, unit_values
from ..noise_models import get_noise_model
from .config import CLEAN_LABEL, ExperimentConfig, RecordingSelection
from .design import RecordingFacts, expected_reference, source_of

Record = Mapping[str, Any]
Correction = Literal["condition", "all"]

#: Row name of the signal that every method received.
INPUT_ROW = "Unprocessed input"
#: Row name of the beat detector applied to the clean reference.
DETECTOR_ROW = "Detector on the clean reference"


@dataclass(frozen=True)
class ConditionInfo:
    """What a noise condition consists of, for sorting, filtering and axes."""

    label: str
    #: Ids of the noise models, in alphabetical order.
    types: tuple[str, ...] = ()
    target_snr_db: float | None = None
    snr_definition: str | None = None
    #: Conditions that differ only in their target SNR share a series and can form a line.
    series: str | None = None


@dataclass(frozen=True)
class UnitValue:
    """Mean of one method in one independent unit."""

    unit: str
    value: float


@dataclass
class MethodSummary:
    method: str
    runs: int
    failed: int
    without_value: int
    #: Why values are missing, each reason once.
    reasons: list[str]
    summary: Summary | None
    values: list[UnitValue]
    processing_class: str | None = None
    uses_privileged_reference: bool = False


@dataclass
class ConditionSummary:
    """One metric in one noise condition and one category of evidence."""

    noise_label: str
    condition: ConditionInfo
    category: str
    #: ``recording``: independent recordings. ``seed``: noise realisations on a single one.
    unit: str | None
    #: Amplitude unit of values in signal units.
    signal_unit: str | None
    methods: list[MethodSummary]
    #: The signal before processing, evaluated in the same way.
    input: Summary | None
    #: Beat detection on the clean reference, for metrics of beat detection.
    detector: Summary | None
    comparisons: list[PairedComparison] = field(default_factory=list)
    unavailable: str | None = None
    #: Lowest and highest SNR of the input inside the evaluation window, by the power definition.
    window_snr_db: tuple[float, float] | None = None


@dataclass
class MetricAnalysis:
    metric: MetricSpec
    baseline: str | None
    confidence: float
    correction: Correction
    conditions: list[ConditionSummary]
    notes: list[str]


def noise_types(records: Sequence[Record]) -> dict[str, str]:
    """Id and name of every type of noise with a known level, in order of appearance."""
    found: dict[str, str] = {}
    for record in records:
        for source in (record.get("error_breakdown") or {}).get("sources", ()):
            found.setdefault(source["type"], source["name"])
    return found


def available_metrics(records: Sequence[Record]) -> dict[str, MetricSpec]:
    """Every quantity that can be summarised for these runs."""
    computed = {name for record in records for name in record.get("output_metrics") or ()}
    result = {name: spec for name, spec in METRICS.items() if name in computed}
    types = noise_types(records)
    if types:
        result |= error_part_metrics(types)
    if any(record.get("elapsed_s") is not None for record in records):
        result |= TIMING
    return result


# Conditions


def condition_info(config: ExperimentConfig) -> dict[str, ConditionInfo]:
    """Describe every noise condition of a design by its label."""
    infos: dict[str, ConditionInfo] = {CLEAN_LABEL: ConditionInfo(CLEAN_LABEL)}
    names: dict[str, str] = {}
    for noise in config.noise_conditions:
        types = tuple(sorted({part.type for part in noise.components}))
        scaled = noise.level_mode == "snr"
        # Two conditions belong to one line only if everything but the level is the same.
        content = json.dumps(noise.model_dump(mode="json", exclude={"label", "target_snr_db"}),
                             sort_keys=True)
        if scaled and content not in names:
            name = " + ".join(dict.fromkeys(get_noise_model(part.type).name
                                            for part in noise.components))
            same = sum(item == name or item.startswith(f"{name}, variant ")
                       for item in names.values())
            names[content] = f"{name}, variant {same + 1}" if same else name
        infos[noise.label] = ConditionInfo(
            noise.label, types, noise.target_snr_db if scaled else None,
            noise.snr_definition if scaled else None, names[content] if scaled else None)
    return infos


def _condition_of(record: Record, facts: RecordingFacts,
                  infos: Mapping[str, ConditionInfo]) -> ConditionInfo:
    """The condition of a run. Noise that came with the recording is named as such."""
    label = record["noise_label"]
    if label == CLEAN_LABEL and facts.noise is not None:
        noise = facts.noise
        series = None
        if noise.target_snr_db is not None:
            series = "Noise contained in the recordings"
        return ConditionInfo(noise.label, noise.types, noise.target_snr_db, noise.snr_definition,
                             series)
    return infos.get(label, ConditionInfo(label))


@dataclass(frozen=True)
class _Run:
    """A record together with what identifies it, worked out once for all metrics."""

    record: Record
    facts: RecordingFacts
    #: File, channel and interval as text.
    segment: str
    source: str
    info: ConditionInfo
    category: str

    @property
    def method(self) -> str:
        return self.record["method"]

    @property
    def seed(self) -> int:
        return self.record["seed"]

    @property
    def completed(self) -> bool:
        return self.record["status"] == "completed"

    @property
    def duration_s(self) -> float:
        selection = self.record["selection"]
        i0, i1 = segment_bounds(self.facts.n_samples, self.facts.fs, selection["start_s"],
                                selection["end_s"])
        return (i1 - i0) / self.facts.fs


def _prepare(records: Sequence[Record], config: ExperimentConfig,
             facts: Mapping[str, RecordingFacts]) -> list[_Run]:
    infos = condition_info(config)
    segments = [json.dumps(record["selection"], sort_keys=True) for record in records]
    # A failed run does not say which reference it would have had. Runs of the same input do.
    kinds = {(segment, record["noise_label"]): record["reference_kind"]
             for segment, record in zip(segments, records, strict=True)
             if record.get("reference_kind")}
    prepared = []
    for segment, record in zip(segments, records, strict=True):
        selection = RecordingSelection.model_validate(record["selection"])
        about = facts[record["recording_id"]]
        kind = kinds.get((segment, record["noise_label"])) or expected_reference(
            selection, about, record["noise_label"] != CLEAN_LABEL)
        prepared.append(_Run(record, about, segment, source_of(selection, about),
                             _condition_of(record, about, infos),
                             evidence_category(kind, about.origin)))
    return prepared


# Values


def _output_value(run: _Run, metric: str) -> float | None:
    """Value of a metric, of the processing time or of a part of the error."""
    record = run.record
    if metric in METRICS:
        return (record.get("output_metrics") or {}).get(metric)
    if metric in TIMING:
        if record.get("elapsed_s") is None:
            return None
        milliseconds = 1e3 * record["elapsed_s"]
        if metric == "processing_time_ms":
            return milliseconds
        return milliseconds * 60.0 / run.duration_s
    parts = record.get("error_breakdown") or {}
    if metric == "distortion_rms":
        return parts.get("distortion_rms")
    return next((source["output_rms"] for source in parts.get("sources", ())
                 if metric == f"residue_rms_{source['type']}"), None)


def _input_value(record: Record, metric: str) -> float | None:
    if metric in METRICS:
        return (record.get("input_metrics") or {}).get(metric)
    return next((source["input_rms"]
                 for source in (record.get("error_breakdown") or {}).get("sources", ())
                 if metric == f"residue_rms_{source['type']}"), None)


def _reason(record: Record, metric: str) -> str | None:
    if metric in METRICS:
        return (record.get("unavailable") or {}).get(metric)
    if metric in TIMING:
        return "The processing time was not recorded."
    parts = record.get("error_breakdown")
    if not parts:
        return "No noise with known components was added."
    kinds = {f"residue_rms_{source['type']}" for source in parts["sources"]}
    if metric != "distortion_rms" and metric not in kinds:
        return "This type of noise is not part of the condition."
    return parts.get("reason")


# Analysis


def _summary_of(observations: Sequence[Observation], method: str, unit: str | None,
                confidence: float) -> tuple[Summary | None, dict[Hashable, float]]:
    values = unit_values(observations, method, unit) if unit else {}
    return (summarise(list(values.values()), confidence) if values else None), values


def analyse(
    records: Sequence[Record],
    config: ExperimentConfig,
    facts: Mapping[str, RecordingFacts],
    metrics: Sequence[str],
    *,
    baseline: str | None = None,
    confidence: float = 0.95,
    correction: Correction = "condition",
    methods: Sequence[str] | None = None,
    conditions: Sequence[str] | None = None,
    recordings: Sequence[str] | None = None,
) -> list[MetricAnalysis]:
    """Summarise metrics per noise condition and category of evidence.

    The filters ``methods``, ``conditions`` and ``recordings`` select runs before anything is
    computed, so that the statistics always describe what is shown. ``conditions`` refers to the
    labels in the result. With ``correction="all"`` the Holm correction covers every comparison
    of one metric, otherwise the methods within one condition.
    """
    specs = METRICS | TIMING | error_part_metrics(noise_types(records))
    for metric in metrics:
        if metric not in specs:
            raise InvalidParameterError(f"Unknown metric '{metric}'.")
    labels = [item.label for item in config.methods]
    for name in [*(methods or ()), *([baseline] if baseline is not None else ())]:
        if name not in labels:
            raise InvalidParameterError(f"'{name}' is not a method of this experiment.")
    shown = [label for label in labels
             if methods is None or label in methods or label == baseline]
    if recordings is not None and not set(recordings) <= {
            item.recording_id for item in config.recordings}:
        raise InvalidParameterError("A selected recording is not part of this experiment.")
    groups: dict[tuple[str, str], list[_Run]] = {}
    for run in _prepare(records, config, facts):
        if recordings is not None and run.record["recording_id"] not in recordings:
            continue
        if conditions is not None and run.info.label not in conditions:
            continue
        groups.setdefault((run.info.label, run.category), []).append(run)
    results = []
    for metric in metrics:
        spec = specs[metric]
        found = [_condition_summary(runs, spec, shown, baseline, confidence)
                 for runs in groups.values()]
        if correction == "all":
            correct([[item for group in found for item in group.comparisons]])
        results.append(MetricAnalysis(spec, baseline, confidence, correction, found,
                                      _notes(found, records, spec, correction, baseline)))
    return results


def _observations(runs: Sequence[_Run], value: Callable[[_Run], float | None],
                  method: str | None = None) -> list[Observation]:
    return [Observation(run.source, run.seed, method or run.method, number, run.segment)
            for run in runs if (number := value(run)) is not None]


def _condition_summary(
    runs: Sequence[_Run], spec: MetricSpec, methods: Sequence[str], baseline: str | None,
    confidence: float,
) -> ConditionSummary:
    metric, info = spec.id, runs[0].info
    done = [run for run in runs if run.completed]
    # One run per input: all methods share the values of the unprocessed signal.
    inputs = list({(run.segment, run.seed): run for run in done}.values())
    observations = _observations([run for run in done if run.method in methods],
                                 lambda run: _output_value(run, metric))
    before = _observations(inputs, lambda run: _input_value(run.record, metric), INPUT_ROW)
    detector = _observations(
        inputs, lambda run: (run.record.get("detector_metrics") or {}).get(metric), DETECTOR_ROW)

    units = {run.facts.units[channel] for run in runs
             if (channel := run.record["selection"]["channel"]) < len(run.facts.units)}
    refused = None
    if spec.unit == "signal" and len(units) > 1:
        refused = ("The recordings have different amplitude units, so values in signal units "
                   "cannot be averaged. Select recordings with one unit.")
        observations, before = [], []
    known = observations or before or detector
    unit = analysis_unit(known) if known else None

    names: dict[str, list[str]] = {}
    for run in runs:
        listed = names.setdefault(run.source, [])
        if run.facts.name not in listed:
            listed.append(run.facts.name)

    def name_of(key: Hashable) -> str:
        return f"seed {key[1]}" if isinstance(key, tuple) else ", ".join(names[str(key)])

    rows = []
    for method in methods:
        own = [run for run in runs if run.method == method]
        finished = [run for run in own if run.completed]
        missing = [run for run in finished if _output_value(run, metric) is None]
        summary, values = _summary_of(observations, method, unit, confidence)
        rows.append(MethodSummary(
            method, len(own), len(own) - len(finished), len(missing),
            list(dict.fromkeys(reason for run in missing
                               if (reason := _reason(run.record, metric)))),
            summary, [UnitValue(name_of(key), value) for key, value in values.items()],
            finished[0].record["processing_class"] if finished else None,
            any(run.record["uses_privileged_reference"] for run in finished),
        ))
    comparisons = []
    # Times depend on the computer. A test over recordings would not make them more general.
    if baseline and metric not in TIMING and any(
            item.method == baseline for item in observations):
        comparisons = compare_to_baseline(observations, baseline, confidence)
    levels = [value for run in inputs
              if (value := (run.record.get("input_metrics") or {}).get("snr_db")) is not None]
    return ConditionSummary(
        info.label, info, runs[0].category, unit, units.pop() if len(units) == 1 else None, rows,
        _summary_of(before, INPUT_ROW, unit, confidence)[0],
        _summary_of(detector, DETECTOR_ROW, unit, confidence)[0],
        comparisons, refused, (min(levels), max(levels)) if levels else None,
    )


def _notes(groups: Sequence[ConditionSummary], records: Sequence[Record], spec: MetricSpec,
           correction: Correction, baseline: str | None) -> list[str]:
    notes = []
    if len({group.category for group in groups}) > 1:
        notes.append("Categories of evidence are kept apart: " + "; ".join(
            EVIDENCE_CATEGORIES[key]["name"]
            for key in dict.fromkeys(group.category for group in groups)) + ".")
    if any(group.unit == "seed" for group in groups):
        notes.append("Where only one independent recording is included, the statistics describe "
                     "noise realisations and do not generalise to other recordings.")
    if spec.id in TIMING and any(record.get("elapsed_s") is not None
                                 and not record.get("warmed_up") for record in records):
        notes.append("These times were measured without a warm-up run, as versions before 0.5.0 "
                     "did. The first run of a method can include one-time costs.")
    if spec.requires == "beats":
        notes.append("Beat detection judges the detector together with the signal. Compare with "
                     f"'{DETECTOR_ROW}': what is missed there is not caused by noise or filter.")
    if baseline and any(group.comparisons for group in groups):
        scope = ("all comparisons shown here" if correction == "all"
                 else "the methods within one condition")
        notes.append(f"The Holm correction covers {scope}. It does not cover other metrics.")
    return notes


# Tables

_STATISTICS = ("n", "mean", "sd", "ci_low", "ci_high", "median", "q1", "q3", "minimum", "maximum")


def summary_rows(analyses: Sequence[MetricAnalysis]) -> list[dict[str, Any]]:
    """Flat table: one row per metric, condition and method, with the input as its own row."""
    rows = []
    for analysis in analyses:
        for group in analysis.conditions:
            unit = analysis.metric.unit
            shared = {
                "metric": analysis.metric.id, "metric_name": analysis.metric.name,
                "unit": (group.signal_unit or "mixed") if unit == "signal" else unit,
                "better": analysis.metric.better, "noise_label": group.noise_label,
                "noise_types": "+".join(group.condition.types) or None,
                "target_snr_db": group.condition.target_snr_db,
                "snr_definition": group.condition.snr_definition,
                "evidence_category": group.category, "analysis_unit": group.unit,
                "confidence": analysis.confidence,
            }

            def line(name: str, role: str, summary: Summary | None, shared=shared,
                     **more: Any) -> dict[str, Any]:
                numbers = {key: getattr(summary, key) if summary else None for key in _STATISTICS}
                return shared | {"row": role, "method": name} | numbers | more

            if group.detector:
                rows.append(line(DETECTOR_ROW, "detector", group.detector))
            if group.input:
                rows.append(line(INPUT_ROW, "input", group.input))
            rows += [
                line(item.method, "method", item.summary, runs=item.runs, failed=item.failed,
                     without_value=item.without_value,
                     processing_class=item.processing_class,
                     uses_privileged_reference=item.uses_privileged_reference,
                     remark=group.unavailable or " ".join(item.reasons) or None)
                for item in group.methods
            ]
    return rows


def comparison_rows(analyses: Sequence[MetricAnalysis]) -> list[dict[str, Any]]:
    """Flat table of all paired comparisons."""
    return [
        {"metric": analysis.metric.id, "noise_label": group.noise_label,
         "evidence_category": group.category, "correction": analysis.correction,
         "confidence": analysis.confidence}
        | {key: value for key, value in vars(item).items() if key != "notes"}
        | {"notes": " ".join(item.notes) or None}
        for analysis in analyses for group in analysis.conditions for item in group.comparisons
    ]


def without_values(analysis: MetricAnalysis) -> MetricAnalysis:
    """The same analysis without the values of single units, for overview tables."""
    return replace(analysis, conditions=[
        replace(group, methods=[replace(item, values=[]) for item in group.methods])
        for group in analysis.conditions])
