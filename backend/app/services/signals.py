"""Signals of finished runs on disk.

Every run keeps its output, and the runs of one input share a file with everything that input
consists of: reference, noise, each noise component and the noisy signal. The files are written
once at full precision and checked against the stored digests whenever they are read.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from research_engine.core import FloatArray, IntArray, array_digest
from research_engine.experiments import Condition

from ..errors import ConflictError


@dataclass
class RunSignals:
    """Everything that belongs to one run, at full precision."""

    fs: float
    #: Position of the segment in the recording.
    first_sample: int
    input: FloatArray
    output: FloatArray
    reference: FloatArray | None
    noise: FloatArray | None
    noise_components: list[FloatArray]
    noise_component_types: list[str]
    beats: IntArray | None
    #: Read from the experiment, or computed again from the configuration.
    stored: bool
    #: Whether the output is bit-identical to the one of the original run.
    identical: bool


def condition_arrays(condition: Condition) -> dict[str, Any]:
    """The parts of an input. Parts that do not exist are left out."""
    arrays: dict[str, Any] = {
        "fs": condition.fs, "first_sample": condition.bounds[0],
        "start_s": condition.bounds[0] / condition.fs, "input": condition.signal,
    }
    if condition.reference is not None:
        arrays["reference"] = condition.reference
    if condition.noise is not None:
        arrays["noise"] = condition.noise.noise
        arrays["noise_components"] = np.stack(condition.noise.components)
        arrays["noise_component_types"] = np.array(
            [detail["type"] for detail in condition.noise.details], dtype="U64")
    if condition.beats is not None:
        arrays["beats"] = condition.beats
    return arrays


class SignalArchive:
    """The signals of one experiment. ``methods`` is the number of runs that share an input."""

    def __init__(self, folder: Path, methods: int) -> None:
        self.folder = folder
        self._methods = methods

    def input_path(self, run_index: int) -> Path:
        return self.folder / f"input_{run_index - run_index % self._methods:05d}.npz"

    def output_path(self, run_index: int) -> Path:
        return self.folder / f"output_{run_index:05d}.npy"

    def keep(self, run_index: int, condition: Condition, output: FloatArray) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        shared = self.input_path(run_index)
        if not shared.exists():
            np.savez(shared, **condition_arrays(condition))
        with self.output_path(run_index).open("xb") as file:
            np.save(file, output)

    def has(self, run_index: int) -> bool:
        return self.output_path(run_index).is_file() and self.input_path(run_index).is_file()

    def load(self, run: dict[str, Any]) -> RunSignals:
        """Read the signals of a stored run. A changed file is an error, not a result."""
        index = run["index"]
        output = np.load(self.output_path(index), allow_pickle=False)
        with np.load(self.input_path(index), allow_pickle=False) as data:
            parts = {name: data[name] for name in data.files}
        if (array_digest(output) != run["output_digest"]
                or array_digest(parts["input"]) != run["input_digest"]):
            raise ConflictError(
                f"The stored signals of run {index} no longer match their checksum. The files in "
                f"{self.folder} were changed after the experiment.")
        return RunSignals(
            float(parts["fs"]), int(parts["first_sample"]), parts["input"], output,
            parts.get("reference"), parts.get("noise"), list(parts.get("noise_components", ())),
            [str(kind) for kind in parts.get("noise_component_types", ())], parts.get("beats"),
            stored=True, identical=True,
        )
