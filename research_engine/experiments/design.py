"""Examination of a design before it runs: settings, related recordings, foreseeable faults.

Everything here works on *facts* about recordings instead of their samples, so that a design with
many long recordings can be checked at once.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from .. import components  # noqa: F401  (registers algorithms, noise models and plugins)
from ..core import (
    ALGORITHMS,
    EngineError,
    InvalidParameterError,
    Origin,
    Recording,
    count,
    segment_bounds,
)
from ..data import original_record, stated_noise_level
from ..evaluation import (
    EVIDENCE_CATEGORIES,
    METRICS,
    ReferenceKind,
    evaluation_window,
    evidence_category,
)
from ..noise_models import get_noise_model
from .config import ExperimentConfig, RecordingSelection

#: Largest amount of signals that one experiment stores, in bytes before compression.
MAX_STORED_BYTES = 2 * 1024**3

#: Two-sided Wilcoxon signed-rank tests cannot reach p < 0.05 with fewer pairs.
_SMALLEST_USEFUL_SAMPLE = 6


# Complete settings


def resolve_design(config: ExperimentConfig) -> ExperimentConfig:
    """Fill in every parameter that was left to its default.

    An experiment stores the result. A default that changes in a later version then cannot change
    what a repetition computes. The numbers are the same as without this step. A setting that no
    recording could make valid is refused here, before anything runs.
    """
    methods = []
    for method in config.methods:
        steps = []
        for index, step in enumerate(method.steps):
            try:
                resolved = ALGORITHMS.get(step.algorithm).resolve(step.parameters)
            except EngineError as error:
                raise type(error)(f"{method.label}, step {index + 1}: {error}") from None
            steps.append(step.model_copy(update={"parameters": resolved}))
        methods.append(method.model_copy(update={"steps": steps}))
    conditions = []
    for noise in config.noise_conditions:
        parts = []
        for part in noise.components:
            try:
                resolved = get_noise_model(part.type).resolve(part.parameters)
            except EngineError as error:
                raise type(error)(f"{noise.label}: {error}") from None
            parts.append(part.model_copy(update={"parameters": resolved}))
        conditions.append(noise.model_copy(update={"components": parts}))
    evaluation = config.evaluation
    if evaluation.metrics is not None:  # a metric named twice would fill two equal columns
        evaluation = evaluation.model_copy(
            update={"metrics": list(dict.fromkeys(evaluation.metrics))})
    return config.model_copy(update={"methods": methods, "noise_conditions": conditions,
                                     "evaluation": evaluation})


# Facts about recordings


@dataclass(frozen=True)
class ContainedNoise:
    """Noise that a recording already contains when it enters the experiment."""

    label: str
    types: tuple[str, ...]
    target_snr_db: float | None = None
    snr_definition: str | None = None


def contained_noise(
    name: str, dataset: str | None, metadata: Mapping[str, Any]
) -> ContainedNoise | None:
    """What is known about the noise in a noisy copy or in a noisy record of NSTDB."""
    added = metadata.get("added_noise")
    if added:
        setting = added.get("configuration", {})
        scaled = setting.get("level_mode") == "snr"
        types = dict.fromkeys(item["type"] for item in added.get("components", ()))
        return ContainedNoise(
            str(added.get("label", "Added noise")), tuple(types),
            setting.get("target_snr_db") if scaled else None,
            setting.get("snr_definition") if scaled else None)
    level = None if "processing" in metadata else stated_noise_level(dataset, name)
    if level is None:
        return None
    return ContainedNoise(f"NSTDB electrode motion, {level:g} dB", ("recorded",), level,
                          "qrs_amplitude")


@dataclass(frozen=True)
class RecordingFacts:
    """What must be known about a recording to plan and to summarise an experiment."""

    id: str
    name: str
    fs: float
    n_samples: int
    origin: Origin
    dataset: str | None = None
    has_ground_truth: bool = False
    is_processed: bool = False
    has_beats: bool = False
    units: tuple[str, ...] = ("unknown",)
    #: The independent source: one person or one original recording. Recordings that share it are
    #: one unit in the statistics.
    source: str = ""
    noise: ContainedNoise | None = None


def independent_source(
    name: str, dataset: str | None, digest: str, metadata: Mapping[str, Any],
    find: Callable[[str], tuple[str, str | None, str, Mapping[str, Any]] | None],
) -> str:
    """Name the independent source of a recording as far as it is known.

    A noisy or filtered copy belongs to the recording it was made from. ``find`` returns the same
    four facts for the identifier of another recording, or ``None`` if it was removed. For
    MIT-BIH records the relations stated by the databases are used. Otherwise the digest decides,
    so that the same data under two names count once.
    """
    for key in ("added_noise", "processing"):
        history = metadata.get(key)
        if history:
            origin = find(history["source_recording_id"])
            if origin is not None:
                return independent_source(*origin, find)
            known = original_record(dataset, history["source_name"])
            return known or f"data {history['source_digest'][:12]}"
    return original_record(dataset, name) or f"data {digest[:12]}"


def facts_of(recording: Recording, identifier: str, dataset: str | None = None) -> RecordingFacts:
    """Facts about a recording at hand, for scripts that work without the backend."""
    return RecordingFacts(
        id=identifier, name=recording.name, fs=recording.fs, n_samples=recording.n_samples,
        origin=recording.origin, dataset=dataset,
        has_ground_truth=recording.ground_truth is not None,
        is_processed=recording.is_processed, has_beats=recording.beat_samples() is not None,
        units=recording.units,
        source=independent_source(recording.name, dataset, recording.digest(),
                                  recording.metadata, lambda _: None),
        noise=contained_noise(recording.name, dataset, recording.metadata),
    )


def source_of(selection: RecordingSelection, facts: RecordingFacts) -> str:
    """The independent source of a selection. What the researcher states takes precedence."""
    return f"stated: {selection.source}" if selection.source else facts.source


def expected_reference(
    selection: RecordingSelection, facts: RecordingFacts, with_noise: bool
) -> ReferenceKind:
    """The kind of reference that :func:`.runner.build_condition` will find."""
    known = facts.origin == "synthetic" and not facts.is_processed
    if selection.paired_reference_id and not facts.has_ground_truth:
        return "paired_recording"
    if known:
        return "synthetic_clean"
    if with_noise or facts.has_ground_truth:
        return "original_before_added_noise"
    return "none"


# Examination


@dataclass(frozen=True)
class Remark:
    """``problem``: runs will fail or the question cannot be answered. ``caution``: the results
    need care. ``note``: worth knowing."""

    kind: Literal["problem", "caution", "note"]
    text: str


def stored_bytes(config: ExperimentConfig, facts: Mapping[str, RecordingFacts]) -> int:
    """Size of the signals of all runs before compression."""
    total = 0
    clean = 1 if config.include_clean_condition or not config.noise_conditions else 0
    for selection in config.recordings:
        item = facts[selection.recording_id]
        end = item.n_samples / item.fs if selection.end_s is None else selection.end_s
        samples = max(0, min(item.n_samples, round(end * item.fs))
                      - round(selection.start_s * item.fs))
        signals = clean * (2 + len(config.methods))
        for noise in config.noise_conditions:
            signals += len(config.seeds) * (3 + len(noise.components) + len(config.methods))
        total += 8 * samples * signals
    return total


def _names(items: Sequence[str], most: int = 6) -> str:
    distinct = list(dict.fromkeys(items))
    shown = ", ".join(distinct[:most])
    return shown if len(distinct) <= most else f"{shown} and {len(distinct) - most} more"


def _failing(config: ExperimentConfig, facts: Mapping[str, RecordingFacts]) -> list[Remark]:
    """Faults that can be foreseen without computing anything."""
    remarks: list[Remark] = []
    faults: dict[str, list[str]] = {}
    for selection in config.recordings:
        item = facts[selection.recording_id]
        try:
            i0, i1 = segment_bounds(item.n_samples, item.fs, selection.start_s, selection.end_s)
            evaluation_window(i1 - i0, item.fs, config.evaluation.edge_exclusion_s)
            if config.noise_conditions and item.has_ground_truth:
                raise InvalidParameterError(
                    "It already contains added noise. Choose the original recording instead.")
            if config.noise_conditions and item.is_processed:
                raise InvalidParameterError(
                    "It is the output of an algorithm, which is no clean signal. Add the noise to "
                    "the original recording instead.")
        except EngineError as error:
            faults.setdefault(str(error), []).append(item.name)
    remarks += [Remark("problem", f"{_names(names)}: {text}") for text, names in faults.items()]

    faults = {}
    for fs in dict.fromkeys(facts[item.recording_id].fs for item in config.recordings):
        for method in config.methods:
            for step in method.steps:
                algorithm = ALGORITHMS.get(step.algorithm)
                try:
                    algorithm.check(algorithm.resolve(step.parameters), fs)
                    if algorithm.requires_reference and step.reference is None:
                        raise InvalidParameterError(
                            f"{algorithm.name} needs a reference input, and none is configured.")
                except EngineError as error:
                    faults.setdefault(f"{method.label} at {fs:g} Hz: {error}", [])
    return remarks + [Remark("problem", text) for text in faults]


def _references(config: ExperimentConfig, facts: Mapping[str, RecordingFacts]) -> list[Remark]:
    """Which metrics the available ground truth permits."""
    chosen = list(METRICS) if config.evaluation.metrics is None else config.evaluation.metrics
    primary = config.primary_metric
    remarks: list[Remark] = []
    with_noise = bool(config.noise_conditions)
    categories: dict[str, list[str]] = {}
    without: list[str] = []
    for selection in config.recordings:
        item = facts[selection.recording_id]
        kind = expected_reference(selection, item, with_noise)
        categories.setdefault(evidence_category(kind, item.origin), []).append(item.name)
        if kind == "none":
            without.append(item.name)
    if len(categories) > 1:
        remarks.append(Remark("note", "The design mixes categories of evidence, which are "
                              "summarised separately: " + "; ".join(
                                  f"{_names(names)} ({EVIDENCE_CATEGORIES[key]['name'].lower()})"
                                  for key, names in categories.items()) + "."))
    needing = [name for name in chosen if "reference" in METRICS[name].requires]
    if without and needing:
        if primary in needing:
            remarks.append(Remark(
                "problem", f"The primary metric, {METRICS[primary].name}, needs a clean "
                f"reference, which does not exist for {_names(without)}."))
        remarks.append(Remark(
            "caution", f"No clean reference exists for {_names(without)}. "
            f"{count(len(needing), 'metric')} cannot be computed there and will be empty."))
    elif config.include_clean_condition and with_noise and "controlled" in categories:
        remarks.append(Remark(
            "note", "Without added noise, the real recordings have no clean reference. That "
            "condition will only show beat detection for them."))
    no_beats = [facts[item.recording_id].name for item in config.recordings
                if not facts[item.recording_id].has_beats]
    if no_beats and any("beats" in METRICS[name].requires for name in chosen):
        kind = "problem" if primary and "beats" in METRICS[primary].requires else "caution"
        remarks.append(Remark(kind, f"No beat annotations exist for {_names(no_beats)}. Metrics "
                              "of beat detection and wave shape will be empty there."))
    return remarks


def _sampling(config: ExperimentConfig, facts: Mapping[str, RecordingFacts]) -> list[Remark]:
    """Whether the design supports conclusions beyond the recordings in it."""
    groups: dict[str, list[str]] = {}
    for selection in config.recordings:
        item = facts[selection.recording_id]
        groups.setdefault(source_of(selection, item), []).append(item.name)
    remarks = [
        Remark("caution", f"{_names(names)} come from one source and count as one in the "
               "statistics.")
        for names in groups.values() if len(set(names)) > 1
    ]
    counted: dict[str, dict[str, str]] = {}
    for selection in config.recordings:
        item = facts[selection.recording_id]
        counted.setdefault(item.source, {}).setdefault(source_of(selection, item), item.name)
    remarks += [
        Remark("caution", f"{_names(list(names.values()))}: signals of the same person or "
               f"recording count as {len(names)} independent sources, because different sources "
               "were stated for them. This makes the sample look larger than it is.")
        for names in counted.values() if len(names) > 1
    ]
    if config.noise_conditions:
        noisy = [facts[item.recording_id].name for item in config.recordings
                 if facts[item.recording_id].noise is not None
                 and not facts[item.recording_id].has_ground_truth]
        if noisy:
            remarks.append(Remark("caution", f"{_names(noisy)} already contain added noise. It "
                                  "would count as part of the clean reference. Choose the original "
                                  "recording instead."))
    unmarked = [facts[item.recording_id].name for item in config.recordings
                if facts[item.recording_id].dataset is None and item.source is None
                and original_record("nstdb", facts[item.recording_id].name)]
    if len(unmarked) > 1:
        remarks.append(Remark("caution", f"{_names(unmarked)} have names of NSTDB records but were "
                              "imported without naming the database. They count as independent "
                              "although NSTDB has only two source recordings. State the source of "
                              "each, or import them from the dataset folder."))
    n = len(groups)
    if n == 1:
        remarks.append(Remark("caution", "All signals come from one recording. The statistics "
                              "then describe the noise seeds and do not generalise."))
    elif n < _SMALLEST_USEFUL_SAMPLE:
        remarks.append(Remark("caution", f"With {n} independent recordings, the two-sided "
                              "Wilcoxon test cannot reach p < 0.05, and confidence intervals "
                              "are wide."))
    if all(facts[item.recording_id].origin == "synthetic" for item in config.recordings):
        remarks.append(Remark("note", "All signals are synthetic, and every beat of one has the "
                              "same shape. The results check methods and say nothing about "
                              "variability between beats or people."))
    return remarks


def _comparison(config: ExperimentConfig) -> list[Remark]:
    remarks: list[Remark] = []
    if not any(all(step.algorithm == "identity" for step in item.steps)
               for item in config.methods):
        remarks.append(Remark("caution", "No method leaves the signal unprocessed. Add 'No "
                              "processing' to see whether a method is better than nothing."))
    if config.primary_metric is None:
        remarks.append(Remark("note", "No primary metric is set. With many metrics, some "
                              "comparison looks favourable by chance."))
    alone = {item.components[0].type for item in config.noise_conditions
             if len({part.type for part in item.components}) == 1}
    mixed = {part.type for item in config.noise_conditions for part in item.components} - alone
    nonlinear = [item.label for item in config.methods
                 if not all(ALGORITHMS.get(step.algorithm).linear for step in item.steps)]
    if mixed and nonlinear:
        types = _names([get_noise_model(kind).name for kind in sorted(mixed)])
        remarks.append(Remark("note", f"{types}: present in mixtures only. For {_names(nonlinear)} "
                              "the remaining error cannot be split by noise type. Add conditions "
                              "with one type each to see which it handles poorly."))
    if any(step.reference is not None and step.reference.kind == "simulated_sensor"
           for item in config.methods for step in item.steps):
        remarks.append(Remark("caution", "A simulated sensor sees the injected noise. Results "
                              "with it are optimistic and are marked as privileged."))
    classes = {step.parameters.get("mode") for item in config.methods for step in item.steps}
    if {"causal", "zero_phase"} <= classes:
        remarks.append(Remark("note", "Causal and offline methods are both present. They answer "
                              "different questions and should not be ranked together."))
    return remarks


def review_design(
    config: ExperimentConfig, facts: Mapping[str, RecordingFacts]
) -> list[Remark]:
    """Everything worth knowing before the design runs, the most serious first."""
    config = resolve_design(config)
    remarks = [*_failing(config, facts), *_references(config, facts), *_sampling(config, facts),
               *_comparison(config)]
    size = stored_bytes(config, facts)
    if config.store_signals and size > MAX_STORED_BYTES:
        remarks.append(Remark("problem", _too_large(size)))
    order = {"problem": 0, "caution": 1, "note": 2}
    return sorted(remarks, key=lambda item: order[item.kind])


def _too_large(size: int) -> str:
    return (f"The signals of all runs need {size / 1024**3:.1f} GB, more than the limit of "
            f"{MAX_STORED_BYTES / 1024**3:g} GB. Switch off storing them. They can then be "
            "recomputed from the configuration.")


def check_storage(config: ExperimentConfig, facts: Mapping[str, RecordingFacts]) -> None:
    """Refuse a design whose signals would not fit."""
    size = stored_bytes(config, facts)
    if config.store_signals and size > MAX_STORED_BYTES:
        raise InvalidParameterError(_too_large(size))


def settings_as_run(
    config: ExperimentConfig, records: Sequence[Mapping[str, Any]]
) -> ExperimentConfig:
    """Complete a design with the parameters that its runs report to have used.

    Designs stored before version 0.5.0 lack the parameters that were left to their defaults. The
    runs name them, so a repetition does not depend on the defaults of the current version.
    """
    used: dict[str, list[dict[str, Any]]] = {}
    noise_used: dict[str, list[dict[str, Any]]] = {}
    for record in records:
        if record["status"] != "completed":
            continue
        used.setdefault(record["method"], [step["parameters"] for step in record["steps"]])
        for step in record["provenance"]:
            if step["operation"] == "add_noise":
                noise_used.setdefault(record["noise_label"],
                                      [part["parameters"] for part in step["components"]])
    methods = [
        method.model_copy(update={"steps": [
            step.model_copy(update={"parameters": found | step.parameters})
            for step, found in zip(method.steps, used[method.label], strict=True)]})
        if method.label in used else method
        for method in config.methods
    ]
    conditions = []
    for noise in config.noise_conditions:
        parts = []
        for part, found in zip(noise.components, noise_used.get(noise.label) or
                               [{} for _ in noise.components], strict=True):
            # A parameter that may be empty is drawn from the seed. The runs report the drawn
            # value, which must not become a fixed setting.
            fixed = {spec.name for spec in get_noise_model(part.type).parameters
                     if not spec.nullable}
            parts.append(part.model_copy(update={"parameters": {
                key: value for key, value in found.items() if key in fixed} | part.parameters}))
        conditions.append(noise.model_copy(update={"components": parts}))
    return config.model_copy(update={"methods": methods, "noise_conditions": conditions})
