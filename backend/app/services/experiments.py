"""Experiment execution, storage, verification and export."""

from __future__ import annotations

import csv
import io
import json
import logging
import queue
import threading
import uuid
from collections import OrderedDict
from typing import Any

import numpy as np

from research_engine.core import EngineError, InvalidParameterError
from research_engine.evaluation import (
    METRICS,
    EvaluationReport,
    Observation,
    compare_to_baseline,
    summarise,
)
from research_engine.evaluation.statistics import analysis_unit, unit_values
from research_engine.experiments import (
    ChainResult,
    Condition,
    ExperimentConfig,
    RunResult,
    RunSpec,
    build_condition,
    environment,
    evaluate_signal,
    execute_run,
    expand,
    run_experiment,
)

from ..database.store import Store, now
from ..errors import ConflictError, NotFoundError
from ..schemas.requests import View
from ..settings import Settings
from .presentation import clean, condition_view, failed_method, method_view
from .recordings import RecordingService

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


def _noise_columns(run: dict[str, Any]) -> dict[str, Any]:
    """Every noise component of a run, and what the method left of each type.

    The residues exist for linear methods only, see :mod:`research_engine.experiments.attribution`.
    """
    details = next((step["components"] for step in run.get("provenance", [])
                    if step["operation"] in ("add_noise", "use_stored_noise")), None)
    breakdown = run.get("error_breakdown") or {"distortion_rms": None, "sources": []}
    columns: dict[str, Any] = {
        "noise_types": "+".join(source["type"] for source in breakdown["sources"]) or None,
        "noise_components": json.dumps(details) if details else None,
        "distortion_rms": breakdown["distortion_rms"],
    }
    for source in breakdown["sources"]:
        columns[f"noise_rms_{source['type']}"] = source["input_rms"]
        columns[f"residue_rms_{source['type']}"] = source["output_rms"]
    return columns


class ExperimentService:
    """Runs experiments one at a time in a background thread."""

    def __init__(self, settings: Settings, store: Store, recordings: RecordingService) -> None:
        self._settings = settings
        self._store = store
        self._recordings = recordings
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._cancelled: set[str] = set()
        self._conditions: OrderedDict[str, tuple[Condition, EvaluationReport]] = OrderedDict()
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
        experiment_id = self._register(config, parent_id)
        self._queue.put(experiment_id)
        return self.get(experiment_id)

    def run_now(self, config: ExperimentConfig) -> dict[str, Any]:
        """Run in the calling thread, for scripts. Does not need :meth:`start`."""
        experiment_id = self._register(config, None)
        self._execute(experiment_id)
        return self.get(experiment_id)

    def _register(self, config: ExperimentConfig, parent_id: str | None) -> str:
        """Validate references to recordings and store the experiment under a new identifier."""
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
        return self.submit(self._config(original), parent_id=experiment_id)

    def cancel(self, experiment_id: str) -> dict[str, Any]:
        if self.get(experiment_id)["status"] in _FINISHED:
            raise ConflictError("The experiment has already ended.")
        self._cancelled.add(experiment_id)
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
        self.get(experiment_id)
        return self._store.runs(experiment_id)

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

        if stopped():
            self._store.set_status(experiment_id, "cancelled", finished_at=now())
            return
        self._store.set_status(experiment_id, "running", started_at=now())
        config = self._config(self.get(experiment_id))
        completed = failed = 0
        for result in run_experiment(config, self._recordings.get, stopped):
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
        """Write the results folder once. Existing files are never replaced."""
        folder = self._settings.results / experiment_id
        folder.mkdir(parents=True, exist_ok=False)
        (folder / "results.json").write_text(self.export_json(experiment_id, outcome),
                                             encoding="utf-8")
        (folder / "results.csv").write_text(self.export_csv(experiment_id), encoding="utf-8")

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

        Waveforms are not stored: the configuration determines them. The returned flag says
        whether the recomputed output is bit-identical to the original one.
        """
        stored = self._run(experiment_id, run_index)
        if stored["status"] != "completed":
            raise ConflictError("The run failed, so it has no output signal.")
        config, spec = self._spec(experiment_id, run_index)
        condition, before = self._condition(config, spec)
        result, chain, _ = execute_run(condition, spec, config.evaluation, before)
        return condition, chain, result.output_digest == stored["output_digest"]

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

    def summary(
        self, experiment_id: str, metric: str, baseline: str | None, confidence: float = 0.95
    ) -> dict[str, Any]:
        """Per-condition statistics over independent units, with paired comparisons."""
        if metric not in METRICS:
            raise InvalidParameterError(f"Unknown metric '{metric}'.")
        experiment = self.get(experiment_id)
        config = self._config(experiment)
        labels = [method.label for method in config.methods]
        if baseline is not None and baseline not in labels:
            raise InvalidParameterError(f"'{baseline}' is not a method of this experiment.")
        groups: dict[str, list[dict[str, Any]]] = {}
        for run in self._store.runs(experiment_id):
            groups.setdefault(run["noise_label"], []).append(run)
        conditions = []
        for label, runs in groups.items():
            observations = [
                Observation(run["recording_id"], run["seed"], run["method"],
                            run["output_metrics"][metric])
                for run in runs
                if run["status"] == "completed" and run["output_metrics"].get(metric) is not None
            ]
            unit = analysis_unit(observations) if observations else None
            rows = []
            for method in labels:
                own = [run for run in runs if run["method"] == method]
                values = list(unit_values(observations, method, unit).values()) if unit else []
                rows.append({
                    "method": method,
                    "runs": len(own),
                    "failed": sum(run["status"] == "failed" for run in own),
                    "without_value": sum(
                        run["status"] == "completed" and run["output_metrics"].get(metric) is None
                        for run in own),
                    "summary": summarise(values, confidence) if values else None,
                })
            comparisons = []
            if baseline and any(item.method == baseline for item in observations):
                comparisons = compare_to_baseline(observations, baseline, confidence)
            conditions.append({"noise_label": label, "unit": unit, "methods": rows,
                               "comparisons": comparisons})
        return clean({"metric": METRICS[metric].to_dict(), "baseline": baseline,
                      "confidence": confidence, "conditions": conditions})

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

    def export_csv(self, experiment_id: str) -> str:
        """One row per run with full-precision values. Missing values are empty cells."""
        experiment = self.get(experiment_id)
        noise = {item["label"]: item for item in experiment["config"]["noise_conditions"]}
        names = {selection["recording_id"]:
                 self._recordings.describe(selection["recording_id"])["name"]
                 for selection in experiment["config"]["recordings"]}
        metrics = experiment["config"]["evaluation"]["metrics"] or list(METRICS)
        runs = self._store.runs(experiment_id)
        kinds = sorted({source["type"] for run in runs
                        for source in (run.get("error_breakdown") or {}).get("sources", [])})
        columns = [
            "experiment_id", "run_index", "recording_id", "recording_name", "channel", "start_s",
            "end_s", "noise_label", "target_snr_db", "snr_definition", "seed", "method", "status",
            "error", "reference_kind", "processing_class", "uses_privileged_reference",
            "noise_types", "noise_components", "distortion_rms",
            *(f"noise_rms_{kind}" for kind in kinds), *(f"residue_rms_{kind}" for kind in kinds),
            *(f"input_{name}" for name in metrics), *(f"output_{name}" for name in metrics),
            "elapsed_s", "input_digest", "output_digest",
        ]
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, columns, lineterminator="\n")
        writer.writeheader()
        for run in runs:
            condition = noise.get(run["noise_label"], {})
            scaled = condition.get("level_mode") == "snr"
            writer.writerow({
                "experiment_id": experiment_id,
                "run_index": run["index"],
                "recording_id": run["recording_id"],
                "recording_name": names[run["recording_id"]],
                "channel": run["selection"]["channel"],
                "start_s": run["selection"]["start_s"],
                "end_s": run["selection"]["end_s"],
                "noise_label": run["noise_label"],
                "target_snr_db": condition["target_snr_db"] if scaled else None,
                "snr_definition": condition["snr_definition"] if scaled else None,
                "seed": run["seed"],
                "method": run["method"],
                "status": run["status"],
                "error": run["error"]["message"] if run["error"] else None,
                "reference_kind": run["reference_kind"],
                "processing_class": run["processing_class"],
                "uses_privileged_reference": run["uses_privileged_reference"],
                **_noise_columns(run),
                **{f"input_{name}": run["input_metrics"].get(name) for name in metrics},
                **{f"output_{name}": run["output_metrics"].get(name) for name in metrics},
                "elapsed_s": run["elapsed_s"],
                "input_digest": run["input_digest"],
                "output_digest": run["output_digest"],
            })
        return buffer.getvalue()

    def export_signals(self, experiment_id: str, run_index: int) -> bytes:
        """Full-precision signals of one run as a compressed NPZ archive."""
        condition, chain, reproduced = self.recompute(experiment_id, run_index)
        empty = np.array([])
        buffer = io.BytesIO()
        np.savez_compressed(
            buffer, fs=condition.fs, start_s=condition.bounds[0] / condition.fs,
            input=condition.signal, output=chain.output,
            reference=condition.reference if condition.reference is not None else empty,
            noise=condition.noise.noise if condition.noise else empty,
            # One row per component, named in the same order.
            noise_components=np.stack(condition.noise.components) if condition.noise else empty,
            noise_component_types=np.array(
                [detail["type"] for detail in condition.noise.details] if condition.noise else [],
                dtype="U64"),
            beats=condition.beats if condition.beats is not None else empty,
            identical_to_original_run=reproduced,
        )
        return buffer.getvalue()

