"""Experiment execution, storage, verification and export."""

from __future__ import annotations

import io
import json
import logging
import queue
import tempfile
import threading
import uuid
from collections import OrderedDict
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np

from research_engine.core import EngineError, InvalidParameterError
from research_engine.evaluation import EVIDENCE_CATEGORIES, METRICS, EvaluationReport
from research_engine.experiments import (
    CLEAN_LABEL,
    ChainResult,
    Condition,
    ExperimentConfig,
    MetricAnalysis,
    RecordingFacts,
    RunResult,
    RunSpec,
    analyse,
    available_metrics,
    build_condition,
    check_storage,
    environment,
    evaluate_signal,
    execute_run,
    expand,
    resolve_design,
    review_design,
    run_experiment,
    settings_as_run,
    source_of,
    stored_bytes,
    without_values,
)

from ..database.store import Store, now
from ..errors import ConflictError, NotFoundError
from ..schemas.requests import AnalysisOptions, View
from ..settings import Settings
from .designs import check_names, write_design
from .export import comparison_table, run_table, summary_table, write_package, write_table
from .presentation import clean, condition_view, failed_method, method_view
from .recordings import RecordingService
from .signals import RunSignals, SignalArchive, condition_arrays

logger = logging.getLogger("cardiosignal.experiments")

_FINISHED = {"completed", "completed_with_failures", "failed", "cancelled", "interrupted"}


def run_record(result: RunResult) -> dict[str, Any]:
    """Flatten a run result into the document that is stored."""
    spec = result.spec
    record = {name: value for name, value in vars(result).items() if name != "spec"}
    return clean({
        "index": spec.index,
        "recording_id": spec.selection.recording_id,
        "selection": spec.selection.model_dump(mode="json"),
        "noise_label": spec.noise_label,
        "seed": spec.seed,
        "method": spec.method.label,
        **record,
    })


def default_baseline(config: ExperimentConfig) -> str:
    """The method that leaves the signal unprocessed, or else the first one."""
    return next((item.label for item in config.methods
                 if all(step.algorithm == "identity" for step in item.steps)),
                config.methods[0].label)


class ExperimentService:
    """Runs experiments one at a time in a background thread."""

    def __init__(self, settings: Settings, store: Store, recordings: RecordingService) -> None:
        self._settings = settings
        self._store = store
        self._recordings = recordings
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._cancelled: set[str] = set()
        self._conditions: OrderedDict[str, tuple[Condition, EvaluationReport]] = OrderedDict()
        self._finished_runs: OrderedDict[str, list[dict[str, Any]]] = OrderedDict()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    # Life cycle

    def start(self) -> None:
        self._store.interrupt_unfinished()
        self._thread = threading.Thread(target=self._work, name="experiments", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Ask the worker to finish the current run and exit."""
        self._cancelled.add("*")
        self._queue.put(None)
        if self._thread is not None:
            self._thread.join(timeout=30)

    # Submission

    def submit(self, config: ExperimentConfig, parent_id: str | None = None) -> dict[str, Any]:
        """Register the experiment and let the background thread run it."""
        if parent_id is None:
            check_names(config)
        experiment_id = self._register(config, parent_id)
        self._queue.put(experiment_id)
        return self.get(experiment_id)

    def run_now(self, config: ExperimentConfig) -> dict[str, Any]:
        """Run in the calling thread, for scripts. Does not need :meth:`start`."""
        experiment_id = self._register(config, None)
        self._execute(experiment_id)
        return self.get(experiment_id)

    def _register(self, config: ExperimentConfig, parent_id: str | None) -> str:
        """Check the design and store it, with all settings, under a new identifier."""
        config = resolve_design(config)
        ids: set[str] = set()
        for selection in config.recordings:
            ids.add(selection.recording_id)
            if selection.paired_reference_id:
                ids.add(selection.paired_reference_id)
        for noise in config.noise_conditions:
            for component in noise.components:
                source = component.parameters.get("recording_id")
                if isinstance(source, str):
                    ids.add(source)
        described = {item: self._recordings.describe(item) for item in sorted(ids)}
        if config.noise_conditions:
            for selection in config.recordings:
                source = described[selection.recording_id]
                if source.get("has_ground_truth"):
                    raise InvalidParameterError(
                        f"{source['name']} already contains added noise. Remove the noise "
                        "conditions, or choose the original recording."
                    )
        check_storage(config, self._facts(config))
        experiment_id = f"exp_{uuid.uuid4().hex[:12]}"
        self._store.add_experiment({
            "id": experiment_id,
            "name": config.name,
            "description": config.description,
            "created_at": now(),
            "parent_id": parent_id,
            "config": config.model_dump(mode="json"),
            "config_digest": config.digest(),
            "environment": environment(),
            "total_runs": config.run_count(),
        }, ids)
        return experiment_id

    def repeat(self, experiment_id: str) -> dict[str, Any]:
        """Run the same configuration again as a new experiment linked to the original."""
        original = self.get(experiment_id)
        config = settings_as_run(self._config(original), self._store.runs(experiment_id))
        return self.submit(config, parent_id=experiment_id)

    def review(self, config: ExperimentConfig) -> dict[str, Any]:
        """Judge a design before it runs. Nothing is stored or computed."""
        facts = self._facts(config)
        size = stored_bytes(config, facts) if config.store_signals else 0
        return clean({
            "runs": config.run_count(), "stored_bytes": size,
            "sources": len({source_of(item, facts[item.recording_id])
                            for item in config.recordings}),
            "remarks": review_design(config, facts),
        })

    def cancel(self, experiment_id: str) -> dict[str, Any]:
        if self.get(experiment_id)["status"] in _FINISHED:
            raise ConflictError("The experiment has already ended.")
        self._cancelled.add(experiment_id)
        # A waiting experiment ends at once. The worker skips it when its turn comes.
        self._store.cancel_waiting(experiment_id)
        return self.get(experiment_id)

    # Retrieval

    def all(self) -> list[dict[str, Any]]:
        return self._store.experiments()

    def get(self, experiment_id: str) -> dict[str, Any]:
        experiment = self._store.experiment(experiment_id)
        if experiment is None:
            raise NotFoundError(f"Experiment {experiment_id} does not exist.")
        return experiment

    def runs(self, experiment_id: str) -> list[dict[str, Any]]:
        """The results of all runs. Those of a finished experiment never change."""
        with self._lock:
            if experiment_id in self._finished_runs:
                self._finished_runs.move_to_end(experiment_id)
                return self._finished_runs[experiment_id]
        finished = self.get(experiment_id)["status"] in _FINISHED
        runs = self._store.runs(experiment_id)
        if finished:
            with self._lock:
                self._finished_runs[experiment_id] = runs
                while len(self._finished_runs) > 2:
                    self._finished_runs.popitem(last=False)
        return runs

    def _facts(self, config: ExperimentConfig) -> dict[str, RecordingFacts]:
        return {item.recording_id: self._recordings.facts(item.recording_id)
                for item in config.recordings}

    def _archive(self, experiment_id: str, config: ExperimentConfig) -> SignalArchive:
        return SignalArchive(self._settings.results / experiment_id / "signals",
                             len(config.methods))

    @staticmethod
    def _config(experiment: dict[str, Any]) -> ExperimentConfig:
        return ExperimentConfig.model_validate(experiment["config"])

    # Execution

    def _work(self) -> None:
        while (experiment_id := self._queue.get()) is not None:
            if "*" in self._cancelled:
                return
            try:
                self._execute(experiment_id)
            except Exception as error:
                # A programming error. The experiment is marked, the traceback goes to the log.
                logger.exception("Experiment %s stopped unexpectedly", experiment_id)
                self._store.set_status(
                    experiment_id, "failed", finished_at=now(),
                    error=f"Internal error ({type(error).__name__}): {error}",
                )

    def _execute(self, experiment_id: str) -> None:
        def stopped() -> bool:
            return experiment_id in self._cancelled or "*" in self._cancelled

        if stopped() or not self._store.start_waiting(experiment_id):
            self._store.cancel_waiting(experiment_id)
            return
        config = self._config(self.get(experiment_id))
        (self._settings.results / experiment_id).mkdir(parents=True, exist_ok=False)
        archive = self._archive(experiment_id, config)

        def keep(condition: Condition, result: RunResult, output: np.ndarray) -> None:
            archive.keep(result.spec.index, condition, output)

        completed = failed = 0
        for result in run_experiment(config, self._recordings.get, stopped,
                                     keep if config.store_signals else None):
            self._store.add_run(experiment_id, run_record(result))
            completed += result.status == "completed"
            failed += result.status == "failed"
        if completed + failed < config.run_count():
            status = "cancelled" if experiment_id in self._cancelled else "interrupted"
        elif not completed:
            status = "failed"
        else:
            status = "completed_with_failures" if failed else "completed"
        error = None
        if status == "failed":
            error = "Every run failed. See the individual runs for the reasons."
        # The files come first: whoever sees a finished experiment must find its results.
        outcome = {"status": status, "finished_at": now(), "error": error}
        self._write_files(experiment_id, outcome)
        self._store.set_status(experiment_id, **outcome)

    def _write_files(self, experiment_id: str, outcome: dict[str, str | None]) -> None:
        """Write the results once. Existing files are never replaced."""
        folder = self._settings.results / experiment_id
        for name, text in (
            ("design.json", self.export_design(experiment_id)),
            ("results.json", self.export_json(experiment_id, outcome)),
            ("results.csv", self.export_csv(experiment_id)),
        ):
            with (folder / name).open("x", encoding="utf-8") as file:
                file.write(text)

    # Recomputation of signals

    def _spec(self, experiment_id: str, run_index: int) -> tuple[ExperimentConfig, RunSpec]:
        config = self._config(self.get(experiment_id))
        specs = expand(config)
        if not 0 <= run_index < len(specs):
            raise NotFoundError(f"Run {run_index} does not exist.")
        return config, specs[run_index]

    def _condition(
        self, config: ExperimentConfig, spec: RunSpec
    ) -> tuple[Condition, EvaluationReport]:
        key = json.dumps([
            spec.selection.model_dump(), spec.noise.model_dump() if spec.noise else None,
            spec.seed, config.evaluation.model_dump(),
        ])
        with self._lock:
            if key in self._conditions:
                self._conditions.move_to_end(key)
                return self._conditions[key]
        condition = build_condition(spec.selection, spec.noise, spec.seed, self._recordings.get)
        entry = condition, evaluate_signal(condition, condition.signal, config.evaluation)
        with self._lock:
            self._conditions[key] = entry
            while len(self._conditions) > 4:
                self._conditions.popitem(last=False)
        return entry

    def recompute(self, experiment_id: str, run_index: int) -> tuple[Condition, ChainResult, bool]:
        """Recreate the signals of a run and check them against the stored digest.

        The configuration determines them. The returned flag says whether the recomputed output is
        bit-identical to the original one.
        """
        stored = self._run(experiment_id, run_index)
        if stored["status"] != "completed":
            raise ConflictError("The run failed, so it has no output signal.")
        config, spec = self._spec(experiment_id, run_index)
        condition, before = self._condition(config, spec)
        result, chain, _ = execute_run(condition, spec, config.evaluation, before)
        return condition, chain, result.output_digest == stored["output_digest"]

    def signals(self, experiment_id: str, run_index: int) -> RunSignals:
        """The signals of a run as they were stored, or recomputed if they were not."""
        run = self._run(experiment_id, run_index)
        if run["status"] != "completed":
            raise ConflictError("The run failed, so it has no output signal.")
        archive = self._archive(experiment_id, self._config(self.get(experiment_id)))
        if archive.has(run_index):
            return archive.load(run)
        condition, chain, identical = self.recompute(experiment_id, run_index)
        parts = condition_arrays(condition)
        return RunSignals(
            condition.fs, condition.bounds[0], condition.signal, chain.output,
            condition.reference, parts.get("noise"),
            condition.noise.components if condition.noise else [],
            [str(kind) for kind in parts.get("noise_component_types", ())], condition.beats,
            stored=False, identical=identical)

    def _run(self, experiment_id: str, run_index: int) -> dict[str, Any]:
        for run in self.runs(experiment_id):
            if run["index"] == run_index:
                return run
        raise NotFoundError(f"Run {run_index} of experiment {experiment_id} has no result.")

    def comparison(
        self, experiment_id: str, run_index: int, methods: list[str] | None, view: View
    ) -> dict[str, Any]:
        """Signals of all methods that share the condition of ``run_index``."""
        config, spec = self._spec(experiment_id, run_index)
        stored = {run["index"]: run for run in self.runs(experiment_id)}
        condition, before = self._condition(config, spec)
        views = []
        for other in expand(config):
            same = (other.selection is spec.selection or other.selection == spec.selection)
            if not (same and other.noise_label == spec.noise_label and other.seed == spec.seed):
                continue
            if methods is not None and other.method.label not in methods:
                continue
            run = stored.get(other.index)
            if run is None:
                continue
            try:
                result, chain, after = execute_run(condition, other, config.evaluation, before)
            except EngineError as error:
                views.append(failed_method(other.method.label, error) | {"run_index": other.index})
                continue
            shown = method_view(condition, other.method, chain, before, after,
                                result.error_breakdown, view)
            # The stored duration is the measurement; recomputation times differ.
            shown |= {"run_index": other.index, "elapsed_s": run["elapsed_s"],
                      "reproduced": result.output_digest == run["output_digest"]}
            views.append(shown)
        return {"condition": condition_view(condition, view), "methods": views}

    # Analysis

    def analyses(self, experiment_id: str, metrics: Sequence[str] | None,
                 options: AnalysisOptions) -> list[MetricAnalysis]:
        """Statistics over independent sources. Without ``metrics``, all that have values."""
        config = self._config(self.get(experiment_id))
        runs = self.runs(experiment_id)
        facts = self._facts(config)
        chosen = list(available_metrics(runs)) if metrics is None else list(metrics)
        # The summaries name a condition by the noise that a recording contains already.
        known = {CLEAN_LABEL, *(item.label for item in config.noise_conditions),
                 *(item.noise.label for item in facts.values() if item.noise is not None)}
        for name in options.conditions or ():
            if name not in known:
                raise InvalidParameterError(
                    f"'{name}' is not a noise condition of this experiment.")
        return analyse(
            runs, config, facts, chosen, baseline=options.baseline,
            confidence=options.confidence, correction=options.correction,
            methods=options.methods, conditions=options.conditions,
            recordings=options.recordings)

    def summary(self, experiment_id: str, metric: str,
                options: AnalysisOptions) -> dict[str, Any]:
        """One metric per condition, with the values of single units and paired comparisons."""
        return clean(self.analyses(experiment_id, [metric], options)[0])

    def table(self, experiment_id: str, metrics: Sequence[str],
              options: AnalysisOptions) -> list[dict[str, Any]]:
        """Several metrics side by side."""
        return clean([without_values(item)
                      for item in self.analyses(experiment_id, metrics, options)])

    def overview(self, experiment_id: str) -> dict[str, Any]:
        """What can be selected: metrics, conditions and recordings."""
        config = self._config(self.get(experiment_id))
        runs, facts = self.runs(experiment_id), self._facts(config)
        metrics = available_metrics(runs)
        # Any metric leads to the same groups.
        groups = (analyse(runs, config, facts, [next(iter(metrics))])[0].conditions
                  if metrics else [])
        return clean({
            "metrics": [spec.to_dict() for spec in metrics.values()],
            "conditions": [vars(group.condition) | {
                "category": group.category, "window_snr_db": group.window_snr_db}
                for group in groups],
            "recordings": [{
                "id": item.recording_id, "name": facts[item.recording_id].name,
                "dataset": facts[item.recording_id].dataset,
                "source": source_of(item, facts[item.recording_id]),
                "contained_noise": noise.label if (noise := facts[item.recording_id].noise)
                else None}
                for item in config.recordings],
            "categories": {key: EVIDENCE_CATEGORIES[key]
                           for key in dict.fromkeys(group.category for group in groups)},
            "default_baseline": default_baseline(config),
            "primary_metric": config.primary_metric,
            "signals_stored": self._archive(experiment_id, config).folder.is_dir(),
        })

    def verification(self, experiment_id: str) -> dict[str, Any]:
        """Compare a repeated experiment with its original, run by run."""
        experiment = self.get(experiment_id)
        if experiment["parent_id"] is None:
            raise ConflictError("This experiment is not a repetition of another one.")
        original = self.get(experiment["parent_id"])
        first = {run["index"]: run for run in self._store.runs(original["id"])}
        second = {run["index"]: run for run in self._store.runs(experiment_id)}
        shared = sorted(set(first) & set(second))
        identical, largest, mismatches = 0, 0.0, []
        for index in shared:
            a, b = first[index], second[index]
            # Later versions compute more metrics. Only those that both runs have can differ.
            common = set(a["output_metrics"]) & set(b["output_metrics"])
            if a["status"] == b["status"] and a["output_digest"] == b["output_digest"] and all(
                a["output_metrics"][name] == b["output_metrics"][name] for name in common
            ):
                identical += 1
                continue
            mismatches.append(index)
            for name, value in a["output_metrics"].items():
                other = b["output_metrics"].get(name)
                if value is not None and other is not None:
                    scale = max(abs(value), abs(other), 1e-300)
                    largest = max(largest, abs(value - other) / scale)
        changes = {
            name: [original["environment"].get(name), experiment["environment"].get(name)]
            for name in sorted(set(original["environment"]) | set(experiment["environment"]))
            if original["environment"].get(name) != experiment["environment"].get(name)
        }
        return {
            "original_id": original["id"],
            "compared_runs": len(shared),
            "expected_runs": original["total_runs"],
            "identical_runs": identical,
            "mismatched_runs": mismatches[:100],
            "largest_relative_metric_difference": largest,
            "environment_changes": changes,
            "complete": len(shared) == original["total_runs"],
        }

    # Export

    def export_json(self, experiment_id: str, outcome: dict[str, Any] | None = None) -> str:
        """Everything about an experiment. ``outcome`` replaces a status not yet stored."""
        experiment = self.get(experiment_id) | (outcome or {})
        document = {
            "experiment": experiment,
            "recordings": [self._recordings.describe(selection["recording_id"])
                           for selection in experiment["config"]["recordings"]],
            "metric_definitions": {name: spec.to_dict() for name, spec in METRICS.items()},
            "runs": self._store.runs(experiment_id),
        }
        return json.dumps(document, indent=2, allow_nan=False, ensure_ascii=False)

    def export_design(self, experiment_id: str) -> str:
        """The design as a file that can be loaded here or in another project."""
        return write_design(self._config(self.get(experiment_id)).model_dump(mode="json"),
                            self._recordings)

    def export_csv(self, experiment_id: str) -> str:
        """One row per run with full-precision values. Missing values are empty cells."""
        experiment = self.get(experiment_id)
        facts = self._facts(self._config(experiment))
        return write_table(*run_table(experiment, self._store.runs(experiment_id), facts))

    def export_table(self, experiment_id: str, kind: str, metrics: Sequence[str] | None,
                     options: AnalysisOptions) -> str:
        """The statistics, or the paired comparisons, as a flat table."""
        analyses = self.analyses(experiment_id, metrics, options)
        return summary_table(analyses) if kind == "summary" else comparison_table(analyses)

    def export_signals(self, experiment_id: str, run_index: int) -> bytes:
        """Full-precision signals of one run as a compressed NPZ archive."""
        run, data = self._run(experiment_id, run_index), self.signals(experiment_id, run_index)
        about = self._recordings.facts(run["recording_id"])
        empty = np.array([])
        buffer = io.BytesIO()
        np.savez_compressed(
            buffer, fs=data.fs, start_s=data.first_sample / data.fs,
            input=data.input, output=data.output,
            reference=data.reference if data.reference is not None else empty,
            noise=data.noise if data.noise is not None else empty,
            # One row per component, named in the same order.
            noise_components=np.stack(data.noise_components) if data.noise_components else empty,
            noise_component_types=np.array(data.noise_component_types, dtype="U64"),
            beats=data.beats if data.beats is not None else empty,
            identical_to_original_run=data.identical, read_from_storage=data.stored,
            experiment_id=experiment_id, run_index=run_index, method=run["method"],
            noise_label=run["noise_label"], seed=run["seed"], recording_name=about.name,
            unit=about.units[run["selection"]["channel"]], reference_kind=run["reference_kind"],
        )
        return buffer.getvalue()

    def export_package(self, experiment_id: str, with_signals: bool) -> Path:
        """Everything about a finished experiment as a ZIP file. The caller deletes the file."""
        experiment = self.get(experiment_id)
        if experiment["status"] not in _FINISHED:
            raise ConflictError("The experiment has not ended yet.")
        config = self._config(experiment)
        runs, facts = self.runs(experiment_id), self._facts(config)
        archive = self._archive(experiment_id, config)
        files: dict[str, Path] | None = None
        index = []
        if with_signals:
            files = {}
            for run in runs:
                if run["status"] != "completed":
                    continue
                number = run["index"]
                if not archive.has(number):
                    raise ConflictError(
                        "This experiment did not store its signals. Export the package without "
                        "them, or repeat the experiment with storing switched on.")
                archive.load(run)  # Verifies the checksums before anything leaves the project.
                paths = archive.input_path(number), archive.output_path(number)
                files |= {f"signals/{path.name}": path for path in paths}
                index.append({
                    "run_index": number, "method": run["method"],
                    "noise_label": run["noise_label"], "seed": run["seed"],
                    "recording_name": facts[run["recording_id"]].name,
                    "input_file": paths[0].name, "output_file": paths[1].name})
        baseline = default_baseline(config) if len(config.methods) > 1 else None
        analyses = self.analyses(experiment_id, None, AnalysisOptions(baseline=baseline))
        with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as file:
            target = Path(file.name)
        try:
            write_package(
                target, experiment=experiment, runs=runs, facts=facts, analyses=analyses,
                baseline=baseline, design=self.export_design(experiment_id),
                results=self.export_json(experiment_id), signals=files, signal_index=index)
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return target
