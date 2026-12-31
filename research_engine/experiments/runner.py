"""Execution of processing chains and experiments.

The runner knows nothing about files, databases or HTTP. Recordings come from a *provider*, a
function mapping an identifier to a :class:`Recording`, so the same code serves the web
backend, command-line scripts and tests.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Literal

import numpy as np

from .. import components  # noqa: F401  (registers algorithms, noise models and plugins)
from ..adaptive import ReferenceContext, build_reference
from ..core import (
    ALGORITHMS,
    NORMAL_BEAT_SYMBOLS,
    EngineError,
    FloatArray,
    IntArray,
    InvalidParameterError,
    ProcessingClass,
    Recording,
    array_digest,
    segment_bounds,
)
from ..evaluation import METRICS, EvaluationConfig, EvaluationReport, ReferenceKind, evaluate
from ..noise_models import NoiseConfig, NoiseRealisation, describe_stored_noise, inject_noise
from ..preprocessing import handle_missing
from .attribution import attribute_error
from .config import CLEAN_LABEL, ExperimentConfig, MethodConfig, RecordingSelection

RecordingProvider = Callable[[str], Recording]

#: Metrics that depend on the beat detector and not on a clean reference.
DETECTION_METRICS = tuple(name for name, spec in METRICS.items() if spec.requires == "beats")


@dataclass
class Condition:
    """An input signal together with all ground truth that legitimately exists for it."""

    selection: RecordingSelection
    recording: Recording
    fs: float
    unit: str
    #: What the methods receive.
    signal: FloatArray
    #: The recording before noise was added. Equals ``signal`` without added noise.
    original: FloatArray
    reference: FloatArray | None
    reference_kind: ReferenceKind
    beats: IntArray | None
    noise: NoiseRealisation | None
    noise_label: str
    seed: int
    bounds: tuple[int, int]
    provenance: list[dict[str, Any]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    #: Requested and measured SNR, if noise was added at a target SNR.
    snr_check: dict[str, Any] | None = None
    #: The noise came with the recording instead of being generated for this condition.
    stored_noise: bool = False
    #: The normal beats among ``beats``, which have one common shape and may be averaged.
    normal_beats: IntArray | None = None
    #: Samples that the recording lacks and that were filled by interpolation.
    missing: np.ndarray | None = None


def build_condition(
    selection: RecordingSelection,
    noise: NoiseConfig | None,
    seed: int,
    provider: RecordingProvider,
) -> Condition:
    """Extract the segment, add noise and decide what may serve as reference."""
    recording = provider(selection.recording_id)
    if recording.is_processed and (noise is not None or recording.ground_truth is not None):
        # The signal before the noise would become the reference, and it is not the truth. It would
        # also favour the filter that made it, since that filter hardly changes it any more.
        raise InvalidParameterError(
            f"'{recording.name}' is the output of an algorithm. With added noise it would serve "
            "as the clean reference, which it is not. Add the noise to the original recording."
        )
    fs = recording.fs
    i0, i1 = segment_bounds(recording.n_samples, fs, selection.start_s, selection.end_s)
    raw = recording.channel(selection.channel)[i0:i1]
    original, filled = handle_missing(raw, fs, selection.missing_policy)
    missing = ~np.isfinite(raw)
    provenance: list[dict[str, Any]] = [
        {"operation": "select_segment", "channel": selection.channel, "first_sample": i0,
         "last_sample_exclusive": i1}
    ]
    notes: list[str] = []
    if filled:
        provenance.append({"operation": "interpolate_missing", "samples": filled})
        notes.append(f"Missing samples filled by linear interpolation: {filled}.")

    def in_segment(samples: IntArray | None) -> IntArray | None:
        return None if samples is None else samples[(samples >= i0) & (samples < i1)] - i0

    beats = in_segment(recording.beat_samples())
    normal_beats = in_segment(recording.beat_samples(NORMAL_BEAT_SYMBOLS))
    # A generated signal is known exactly, but not after an algorithm has changed it.
    known_exactly = recording.origin == "synthetic" and not recording.is_processed
    if recording.is_processed:
        notes.append("This recording is the output of an algorithm and does not count as a clean "
                     "reference. To evaluate a method, apply it to the original recording.")

    truth = recording.ground_truth
    if truth is not None:
        if noise is not None or selection.paired_reference_id:
            raise InvalidParameterError(
                "This recording already contains added noise and carries its own clean "
                "reference. Choose the original recording to add other noise."
            )
        clean = truth.clean[i0:i1, selection.channel].copy()
        added = recording.metadata.get("added_noise", {})
        stored = describe_stored_noise(
            clean, truth.noise[i0:i1, selection.channel].copy(), fs, normal_beats,
            [part[i0:i1, selection.channel].copy() for part in truth.components],
            added.get("components"), i0 / fs,
        )
        provenance.append({"operation": "use_stored_noise", "components": stored.details,
                           "achieved": stored.achieved})
        label = str(added.get("label", "Added noise"))
        if "seed" in added:
            label += f", seed {added['seed']}"
        return Condition(
            selection, recording, fs, recording.units[selection.channel], original, clean, clean,
            "synthetic_clean" if known_exactly else "original_before_added_noise",
            beats, stored, label, seed, (i0, i1), provenance, notes, stored_noise=True,
            normal_beats=normal_beats, missing=missing,
        )

    reference: FloatArray | None
    kind: ReferenceKind
    realisation: NoiseRealisation | None = None
    check: dict[str, Any] | None = None
    signal = original
    if noise is not None:
        if selection.paired_reference_id:
            raise InvalidParameterError(
                "A recording with a paired clean reference already contains noise. Remove the "
                "pairing to add controlled noise."
            )
        mixture = inject_noise(original, fs, noise, seed, beats=normal_beats, resolver=provider)
        realisation, signal, check = mixture.realisation, mixture.noisy, mixture.check
        provenance.append({"operation": "add_noise", "seed": seed,
                           "configuration": noise.model_dump(mode="json"),
                           "components": realisation.details, "achieved": realisation.achieved,
                           "snr_check": check})
    if selection.paired_reference_id:
        reference, note = _paired_reference(selection, recording, provider, (i0, i1))
        kind = "paired_recording"
        notes.append(note)
    elif known_exactly:
        reference, kind = original, "synthetic_clean"
    elif noise is not None:
        reference, kind = original, "original_before_added_noise"
    else:
        reference, kind = None, "none"
    return Condition(
        selection, recording, fs, recording.units[selection.channel], signal, original, reference,
        kind, beats, realisation, noise.label if noise else CLEAN_LABEL, seed, (i0, i1),
        provenance, notes, check, normal_beats=normal_beats, missing=missing,
    )


def _paired_reference(
    selection: RecordingSelection,
    recording: Recording,
    provider: RecordingProvider,
    bounds: tuple[int, int],
) -> tuple[FloatArray, str]:
    assert selection.paired_reference_id is not None
    if selection.paired_reference_id == selection.recording_id:
        raise InvalidParameterError("A recording cannot be its own clean reference.")
    clean = provider(selection.paired_reference_id)
    if clean.is_processed:
        raise InvalidParameterError(
            f"'{clean.name}' is the output of an algorithm and cannot serve as clean reference."
        )
    if clean.fs != recording.fs:
        raise InvalidParameterError(
            f"The paired reference is sampled at {clean.fs:g} Hz, not {recording.fs:g} Hz."
        )
    if selection.channel >= clean.n_channels or bounds[1] > clean.n_samples:
        raise InvalidParameterError("The paired reference does not cover this channel or segment.")
    if clean.units[selection.channel] != recording.units[selection.channel]:
        raise InvalidParameterError("The paired reference uses different amplitude units.")
    raw = clean.channel(selection.channel)[bounds[0] : bounds[1]]
    values, _ = handle_missing(raw, clean.fs, selection.missing_policy)
    return values, _pairing_note(recording, clean, selection.channel, bounds)


def _pairing_note(
    recording: Recording, clean: Recording, channel: int, bounds: tuple[int, int]
) -> str:
    """How well two recordings agree, so that a wrong pairing is noticed.

    Blocks of one second are compared, and a block agrees if the difference is constant in it.
    A single constant for the whole recording would not do: the records of NSTDB start 5.12 mV
    below their originals, and after every noisy interval they stay at the last level of the noise.
    """
    n = min(recording.n_samples, clean.n_samples)
    a, b = recording.channel(channel)[:n], clean.channel(channel)[:n]
    limit = 1e-9 * max(1.0, float(np.max(np.abs(b[np.isfinite(b)]), initial=0.0)))
    size = max(1, min(round(recording.fs), bounds[1] - bounds[0]))

    def agreement(start: int, stop: int) -> tuple[float, FloatArray]:
        """Share of agreeing blocks and the level of each. Blocks with gaps do not agree."""
        difference = (a - b)[start : start + (stop - start) // size * size].reshape(-1, size)
        constant = np.ptp(difference, axis=1) <= limit
        levels = difference[constant, 0]
        return 100 * float(constant.mean()), np.where(np.abs(levels) <= limit, 0.0, levels)

    overall, _ = agreement(0, n)
    here, levels = agreement(*bounds)
    unit = "" if clean.units[channel] == "unknown" else f" {clean.units[channel]}"
    text = (f"Paired reference '{clean.name}': {overall:.1f} % of the recording and {here:.1f} % "
            "of this segment equal it, compared in blocks of one second")
    if not levels.any():
        text += ". "
    elif np.ptp(levels) <= limit:
        text += (f", apart from a constant level of {levels[0]:+.4g}{unit}. The level counts as "
                 "error only if the raw offset convention is chosen. ")
    else:
        text += (f", apart from a level that changes between {levels.min():+.4g} and "
                 f"{levels.max():+.4g}{unit}. These changes count as error. Choose a segment "
                 "within one noisy interval to avoid them. ")
    return text + "That the two recordings correspond is the researcher's declaration."


@dataclass
class ChainResult:
    """Output of a processing chain."""

    output: FloatArray
    processing_class: ProcessingClass
    steps: list[dict[str, Any]]
    warnings: list[str]
    #: Traces of the last step, e.g. the interference estimate of an adaptive filter.
    traces: dict[str, FloatArray]
    elapsed_s: float
    uses_privileged_reference: bool
    settling_s: float


def run_chain(condition: Condition, method: MethodConfig) -> ChainResult:
    """Apply the steps in order. Later steps receive the output of earlier ones."""
    current = condition.signal
    steps: list[dict[str, Any]] = []
    warnings: list[str] = []
    traces: dict[str, FloatArray] = {}
    classes: list[ProcessingClass] = []
    elapsed, privileged, settling = 0.0, False, 0
    for index, step in enumerate(method.steps):
        algorithm = ALGORITHMS.get(step.algorithm)
        reference_values, reference_info = None, None
        takes_reference = algorithm.requires_reference or algorithm.optional_reference
        if step.reference is not None and takes_reference:
            context = ReferenceContext(
                fs=condition.fs,
                signal=current,
                clean=condition.original if condition.noise else None,
                noise=condition.noise.noise if condition.noise else None,
                noise_components=condition.noise.components if condition.noise else [],
                channel_provider=lambda channel: _reference_channel(condition, channel),
                primary_channel=condition.selection.channel,
                seed=condition.seed,
            )
            built = build_reference(step.reference, context)
            built.examine(current, condition.fs)
            reference_values, reference_info = built.values, built.to_dict()
            privileged = privileged or built.privileged
            warnings += [f"Step {index + 1}: {text}" for text in built.warnings]
        result = algorithm.process(current, condition.fs, step.parameters, reference_values)
        current = result.output
        traces = result.traces
        elapsed += result.elapsed_s
        settling = max(settling, result.transient_samples)
        classes.append(result.processing_class)
        warnings += [f"Step {index + 1}: {text}" for text in result.warnings]
        steps.append({
            "algorithm": algorithm.id,
            "name": algorithm.name,
            "version": algorithm.version,
            "parameters": result.parameters,
            "processing_class": result.processing_class,
            "diagnostics": result.diagnostics,
            "delay_samples": result.delay_samples,
            "transient_s": result.transient_samples / condition.fs,
            "reference": reference_info,
            "elapsed_s": result.elapsed_s,
        })
    overall: ProcessingClass = "causal"
    if "offline_block" in classes:
        overall = "offline_block"
    elif "offline_zero_phase" in classes:
        overall = "offline_zero_phase"
    return ChainResult(current, overall, steps, warnings, traces, elapsed, privileged,
                       settling / condition.fs)


def _reference_channel(condition: Condition, channel: int) -> FloatArray:
    i0, i1 = condition.bounds
    values, _ = handle_missing(
        condition.recording.channel(channel)[i0:i1], condition.fs,
        condition.selection.missing_policy,
    )
    return values


def evaluate_signal(
    condition: Condition, signal: FloatArray, config: EvaluationConfig, delay_samples: float = 0.0
) -> EvaluationReport:
    """Evaluate any signal belonging to ``condition`` against its ground truth.

    ``delay_samples`` is the constant delay that the method is known to have. It is not removed
    from the signal; it only tells the lag estimate where to search.
    """
    return evaluate(signal, condition.fs, reference=condition.reference,
                    reference_kind=condition.reference_kind, beats=condition.beats, config=config,
                    normal_beats=condition.normal_beats, unprocessed=condition.signal,
                    expected_lag=round(delay_samples),
                    noise_active=condition.noise.active if condition.noise else None)


def detector_on_reference(
    condition: Condition, config: EvaluationConfig
) -> dict[str, float | None]:
    """Beat detection on the clean reference itself.

    The detector makes mistakes even there. Without this result they would look like damage done
    by the noise or by the method.
    """
    chosen = [name for name in config.metrics or METRICS if name in DETECTION_METRICS]
    if condition.reference is None or condition.beats is None or not chosen:
        return {}
    report = evaluate(condition.reference, condition.fs, reference=None, reference_kind="none",
                      beats=condition.beats,
                      config=config.model_copy(update={"metrics": chosen}))
    return report.values if report.beat_counts is not None else {}


@dataclass
class RunSpec:
    """Position of one run in the factorial design."""

    index: int
    selection: RecordingSelection
    noise: NoiseConfig | None
    seed: int
    method: MethodConfig

    @property
    def noise_label(self) -> str:
        return self.noise.label if self.noise else CLEAN_LABEL


@dataclass
class RunResult:
    spec: RunSpec
    status: Literal["completed", "failed"]
    error: dict[str, str] | None = None
    reference_kind: ReferenceKind | None = None
    #: Metrics of the unprocessed input and of the output, computed identically.
    input_metrics: dict[str, float | None] = field(default_factory=dict)
    output_metrics: dict[str, float | None] = field(default_factory=dict)
    unavailable: dict[str, str] = field(default_factory=dict)
    beat_counts: dict[str, int] | None = None
    band_powers: list[dict[str, Any]] = field(default_factory=list)
    processing_class: ProcessingClass | None = None
    uses_privileged_reference: bool = False
    steps: list[dict[str, Any]] = field(default_factory=list)
    provenance: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    recording_digest: str | None = None
    input_digest: str | None = None
    output_digest: str | None = None
    window_s: tuple[float, float] | None = None
    elapsed_s: float | None = None
    #: Distortion and residue of each noise type, see :mod:`.attribution`.
    error_breakdown: dict[str, Any] | None = None
    #: Beat detection on the clean reference: what the detector gets wrong without any noise or
    #: filter. Empty without a reference or without annotated beats.
    detector_metrics: dict[str, float | None] = field(default_factory=dict)
    #: The method ran once before it was timed. Results of versions before 0.5.0 lack this.
    warmed_up: bool = False


def expand(config: ExperimentConfig) -> list[RunSpec]:
    """List all runs. Runs sharing a condition are adjacent."""
    conditions: list[tuple[NoiseConfig | None, int]] = []
    if config.include_clean_condition or not config.noise_conditions:
        conditions.append((None, config.seeds[0]))
    conditions += [(noise, seed) for noise in config.noise_conditions for seed in config.seeds]
    specs: list[RunSpec] = []
    for selection in config.recordings:
        for noise, seed in conditions:
            for method in config.methods:
                specs.append(RunSpec(len(specs), selection, noise, seed, method))
    return specs


def process_and_evaluate(
    condition: Condition, method: MethodConfig, evaluation: EvaluationConfig
) -> tuple[ChainResult, EvaluationReport]:
    """Apply a method and evaluate its output, with a warning if transients reach the metrics."""
    chain = run_chain(condition, method)
    if chain.settling_s > evaluation.edge_exclusion_s:
        chain.warnings.append(
            f"The slowest step needs up to {chain.settling_s:.2f} s to settle, but only "
            f"{evaluation.edge_exclusion_s:g} s are excluded at each end. The metrics may "
            "include start-up or boundary effects."
        )
    delay = sum(step["delay_samples"] or 0.0 for step in chain.steps)
    return chain, evaluate_signal(condition, chain.output, evaluation, delay)


def execute_run(
    condition: Condition, spec: RunSpec, evaluation: EvaluationConfig,
    input_report: EvaluationReport | None = None,
    detector: dict[str, float | None] | None = None,
) -> tuple[RunResult, ChainResult, EvaluationReport]:
    """Process and evaluate one run on a prepared condition.

    The first result is what an experiment stores. The others hold the signals behind it.
    """
    before = input_report or evaluate_signal(condition, condition.signal, evaluation)
    if detector is None:
        detector = detector_on_reference(condition, evaluation)
    chain, after = process_and_evaluate(condition, spec.method, evaluation)
    result = RunResult(
        spec=spec,
        status="completed",
        reference_kind=condition.reference_kind,
        input_metrics=before.values,
        output_metrics=after.values,
        unavailable=after.unavailable,
        beat_counts=after.beat_counts,
        band_powers=after.band_powers,
        processing_class=chain.processing_class,
        uses_privileged_reference=chain.uses_privileged_reference,
        steps=chain.steps,
        provenance=condition.provenance,
        warnings=condition.notes + chain.warnings,
        recording_digest=condition.recording.digest(),
        input_digest=array_digest(condition.signal),
        output_digest=array_digest(chain.output),
        window_s=after.window_s,
        elapsed_s=chain.elapsed_s,
        error_breakdown=attribute_error(condition, spec.method, chain, evaluation),
        detector_metrics=detector,
    )
    return result, chain, after


def _warm_up(condition: Condition, method: MethodConfig) -> None:
    """Run a method once without using the result.

    The first call of a library function includes one-time costs, such as filling caches. They
    would be charged to whichever run happens to come first.
    """
    # A failure is not reported here, because the run itself will fail in the same way.
    with contextlib.suppress(EngineError):
        run_chain(condition, method)


def run_experiment(
    config: ExperimentConfig,
    provider: RecordingProvider,
    should_stop: Callable[[], bool] = lambda: False,
    keep: Callable[[Condition, RunResult, FloatArray], None] | None = None,
) -> Iterator[RunResult]:
    """Yield the result of every run in design order.

    An anticipated failure, such as an invalid cutoff for one recording's sampling frequency,
    is recorded on that run and the experiment continues. Programming errors propagate.
    ``keep`` receives the condition, the result and the output signal of every completed run.
    """
    shared: dict[str, Any] = {}
    warm: set[tuple[str, float, int]] = set()
    for spec in expand(config):
        if should_stop():
            return
        key = (id(spec.selection), spec.noise_label, spec.seed)
        try:
            if shared.get("key") != key:
                shared = {"key": key, "error": None}
                try:
                    condition = build_condition(spec.selection, spec.noise, spec.seed, provider)
                    shared["condition"] = condition
                    shared["input"] = evaluate_signal(
                        condition, condition.signal, config.evaluation
                    )
                    shared["detector"] = detector_on_reference(condition, config.evaluation)
                except EngineError as error:
                    shared["error"] = error
            if shared["error"] is not None:
                raise shared["error"]
            condition = shared["condition"]
            situation = spec.method.label, condition.fs, condition.signal.size
            if situation not in warm:
                warm.add(situation)
                _warm_up(condition, spec.method)
            result, chain, _ = execute_run(condition, spec, config.evaluation, shared["input"],
                                           shared["detector"])
            result.warmed_up = True
        except EngineError as error:
            yield RunResult(spec, "failed", {"code": error.code, "message": str(error)})
            continue
        if keep is not None:
            keep(condition, result, chain.output)
        yield result
