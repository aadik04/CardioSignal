"""Import, storage and retrieval of recordings."""

from __future__ import annotations

import hashlib
import json
import shutil
import tempfile
import threading
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any

import numpy as np

from research_engine.core import Annotations, DataImportError, GroundTruth, Recording, count
from research_engine.data import (
    generate_ecg,
    is_safe_name,
    list_records,
    load_csv,
    load_wfdb,
    record_files,
)
from research_engine.evaluation import EvaluationConfig
from research_engine.experiments import (
    MethodConfig,
    RecordingFacts,
    RecordingSelection,
    contained_noise,
    independent_source,
    noisy_recording,
    processed_recording,
)
from research_engine.noise_models import NoiseConfig
from research_engine.preprocessing import missing_runs

from ..database.store import Store, now
from ..errors import ConflictError, NotFoundError
from ..settings import Settings

_CACHE_SIZE = 6


class RecordingService:
    """Stores the untouched source files, a canonical numerical copy and a description."""

    def __init__(self, settings: Settings, store: Store) -> None:
        self._settings = settings
        self._store = store
        self._cache: OrderedDict[str, Recording] = OrderedDict()
        self._lock = threading.Lock()

    # Creation

    def create_synthetic(self, parameters: dict[str, Any], name: str | None) -> dict[str, Any]:
        return self._save(generate_ecg(parameters, name=name), {})

    def create_noisy(
        self, selection: RecordingSelection, noise: NoiseConfig, seed: int, name: str | None
    ) -> dict[str, Any]:
        """Store a segment with added noise, together with the clean segment and the noise."""
        dataset = self.describe(selection.recording_id)["dataset"]
        recording = noisy_recording(selection, noise, seed, self.get, name=name)
        return self._save(recording, {}, dataset=dataset)

    def create_processed(
        self, selection: RecordingSelection, method: MethodConfig, noise: NoiseConfig | None,
        seed: int, evaluation: EvaluationConfig, name: str | None,
    ) -> dict[str, Any]:
        """Apply a method and store its output. Every call creates a new recording."""
        dataset = self.describe(selection.recording_id)["dataset"]
        recording = processed_recording(selection, method, self.get, noise=noise, seed=seed,
                                        evaluation=evaluation, name=name)
        return self._save(recording, {}, dataset=dataset, reuse=False)

    def import_csv(self, filename: str, content: bytes, **options: Any) -> dict[str, Any]:
        name = Path(filename.replace("\\", "/")).name or "recording.csv"
        recording = load_csv(content, name=Path(name).stem or name, **options)
        return self._save(recording, {_storage_name(name): content})

    def import_wfdb_files(
        self, files: dict[str, bytes], annotator: str | None
    ) -> list[dict[str, Any]]:
        """Import every record contained in a set of uploaded files."""
        for name in files:
            if not is_safe_name(name):
                raise DataImportError(f"File name not allowed: {name!r}.")
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            for name, content in files.items():
                (directory / name).write_bytes(content)
            records = list_records(directory)
            if not records:
                raise DataImportError("No WFDB header (.hea) is among the files.")
            loaded = [(load_wfdb(directory, record, annotator=annotator),
                       [path.name for path in record_files(directory, record)])
                      for record in records]
        return [self._save(recording, {name: files[name] for name in names})
                for recording, names in loaded]

    def list_directory(self, directory: str) -> list[str]:
        return list_records(_directory(directory))

    def import_wfdb_path(
        self, directory: str, record: str, annotator: str | None, dataset: str | None
    ) -> dict[str, Any]:
        """Import from a local dataset folder. The originals stay where they are."""
        folder = _directory(directory)
        recording = load_wfdb(folder, record, annotator=annotator)
        sources = [
            {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for path in record_files(folder, record)
        ]
        return self._save(recording, {}, sources=sources, dataset=dataset)

    def _save(
        self, recording: Recording, files: dict[str, bytes],
        sources: list[dict[str, str]] | None = None, dataset: str | None = None,
        reuse: bool = True,
    ) -> dict[str, Any]:
        """Store a recording, or return an equal one if ``reuse`` is set.

        Equal means the same samples and also the same name, channels, units, annotations and
        dataset. Otherwise a second import with a corrected unit would return the wrong one.
        Two methods can give equal samples, so filtered signals are never merged: each keeps the
        history that produced it.
        """
        digest = recording.digest()
        with self._lock:
            wanted = _identity(_describe("", recording, digest, [], dataset))
            for existing in self._store.find_recordings(digest, recording.name) if reuse else ():
                if _identity(existing) == wanted and self._same_annotations(
                        existing["id"], recording):
                    return existing | {"already_existed": True}
            recording_id = f"rec_{uuid.uuid4().hex[:12]}"
            sources = list(sources or [])
            if files:
                folder = self._settings.raw / recording_id
                folder.mkdir(parents=True)
                for name, content in files.items():
                    path = folder / name
                    path.write_bytes(content)
                    path.chmod(0o444)  # originals are never modified
                    sources.append({"path": str(path.relative_to(self._settings.home)),
                                    "sha256": hashlib.sha256(content).hexdigest()})
            annotations = recording.annotations
            truth = recording.ground_truth
            parts = {} if truth is None else {"clean": truth.clean, "noise": truth.noise}
            if truth is not None and truth.components:
                parts["noise_components"] = np.stack(truth.components)
            np.savez_compressed(
                self._settings.processed / f"{recording_id}.npz",
                signals=recording.signals,
                fs=recording.fs,
                annotation_samples=annotations.samples if annotations else np.array([], np.int64),
                annotation_symbols=np.array(annotations.symbols if annotations else [], "U8"),
                **parts,
            )
            description = _describe(recording_id, recording, digest, sources, dataset)
            (self._settings.metadata / f"{recording_id}.json").write_text(
                json.dumps(description, indent=2, allow_nan=False), encoding="utf-8"
            )
            self._store.add_recording(recording_id, description)
            self._remember(recording_id, recording)
        return description | {"already_existed": False}

    def _same_annotations(self, recording_id: str, recording: Recording) -> bool:
        """Compare the annotations with those of a stored recording. The caller holds the lock."""
        path = self._settings.processed / f"{recording_id}.npz"
        if recording.annotations is None or not path.is_file():
            return True
        with np.load(path, allow_pickle=False) as data:
            return (np.array_equal(data["annotation_samples"], recording.annotations.samples)
                    and tuple(map(str, data["annotation_symbols"]))
                    == tuple(recording.annotations.symbols))

    # Retrieval

    def all(self) -> list[dict[str, Any]]:
        return self._store.recordings()

    def describe(self, recording_id: str) -> dict[str, Any]:
        description = self._store.recording(recording_id)
        if description is None:
            raise NotFoundError(f"Recording {recording_id} does not exist.")
        return description

    def with_digest(self, digest: str) -> list[dict[str, Any]]:
        """Recordings whose samples and sampling frequency have this digest."""
        return self._store.recordings_with_digest(digest)

    def facts(self, recording_id: str) -> RecordingFacts:
        """What planning and summarising an experiment needs, without loading the samples."""
        about = self.describe(recording_id)

        def find(identifier: str) -> tuple[str, str | None, str, dict[str, Any]] | None:
            other = self._store.recording(identifier)
            return None if other is None else (other["name"], other["dataset"], other["digest"],
                                               other["metadata"])

        name, dataset, metadata = about["name"], about["dataset"], about["metadata"]
        annotations = about["annotations"]
        return RecordingFacts(
            id=recording_id, name=name, fs=about["fs"], n_samples=about["n_samples"],
            origin=about["origin"], dataset=dataset,
            has_ground_truth=about.get("has_ground_truth", False),
            is_processed=about.get("is_processed", False),
            has_beats=annotations is not None and annotations["beats"] > 0,
            units=tuple(channel["unit"] for channel in about["channels"]),
            source=independent_source(name, dataset, about["digest"], metadata, find),
            noise=contained_noise(name, dataset, metadata),
        )

    def get(self, recording_id: str) -> Recording:
        """Load a recording and verify that its stored data are unchanged."""
        with self._lock:
            if recording_id in self._cache:
                self._cache.move_to_end(recording_id)
                return self._cache[recording_id]
        description = self.describe(recording_id)
        path = self._settings.processed / f"{recording_id}.npz"
        if not path.is_file():
            raise NotFoundError(f"The stored data of recording {recording_id} are missing.")
        with np.load(path, allow_pickle=False) as data:
            annotations = None
            if description["annotations"] is not None:
                annotations = Annotations(
                    data["annotation_samples"].astype(np.int64),
                    tuple(str(symbol) for symbol in data["annotation_symbols"]),
                    description["annotations"]["source"],
                )
            truth = None
            if "clean" in data:
                components = data.get("noise_components", ())
                truth = GroundTruth(data["clean"], data["noise"], tuple(components))
            recording = Recording(
                name=description["name"],
                signals=data["signals"],
                fs=float(data["fs"]),
                channel_names=tuple(channel["name"] for channel in description["channels"]),
                units=tuple(channel["unit"] for channel in description["channels"]),
                origin=description["origin"],
                source_format=description["source_format"],
                annotations=annotations,
                metadata=description["metadata"],
                provenance=tuple(description["provenance"]),
                ground_truth=truth,
                start_time_s=description.get("start_time_s"),
                warnings=tuple(description.get("warnings", ())),
            )
        if recording.digest() != description["digest"]:
            raise ConflictError(
                f"The stored data of recording {recording_id} no longer match their checksum."
            )
        with self._lock:
            self._remember(recording_id, recording)
        return recording

    def delete(self, recording_id: str) -> None:
        """Remove a recording that no experiment depends on."""
        self.describe(recording_id)
        users = self._store.recording_users(recording_id)
        if users:
            raise ConflictError(
                f"This recording is used by {count(len(users), 'experiment')} and is kept so that "
                "the results remain reproducible."
            )
        with self._lock:
            self._store.remove_recording(recording_id)
            self._cache.pop(recording_id, None)
            shutil.rmtree(self._settings.raw / recording_id, ignore_errors=True)
            (self._settings.processed / f"{recording_id}.npz").unlink(missing_ok=True)
            (self._settings.metadata / f"{recording_id}.json").unlink(missing_ok=True)

    def _remember(self, recording_id: str, recording: Recording) -> None:
        self._cache[recording_id] = recording
        self._cache.move_to_end(recording_id)
        while len(self._cache) > _CACHE_SIZE:
            self._cache.popitem(last=False)


def _directory(text: str) -> Path:
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise DataImportError("Enter the absolute path of the dataset folder.")
    if not path.is_dir():
        raise DataImportError(f"{path} is not a folder.")
    return path


def _storage_name(name: str) -> str:
    return name if is_safe_name(name) else "original.csv"


def _identity(description: dict[str, Any]) -> dict[str, Any]:
    """What must agree, besides samples and name, for two recordings to be the same one."""
    about = {name: description.get(name) for name in
             ("origin", "dataset", "annotations", "start_time_s", "is_processed")}
    about["channels"] = [(item["name"], item["unit"]) for item in description["channels"]]
    about["warnings"] = list(description.get("warnings", ()))
    return about


def _describe(
    recording_id: str, recording: Recording, digest: str, sources: list[dict[str, str]],
    dataset: str | None,
) -> dict[str, Any]:
    channels = []
    for index in range(recording.n_channels):
        x = recording.signals[:, index]
        gaps = missing_runs(x)
        finite = x[np.isfinite(x)]
        channels.append({
            "index": index,
            "name": recording.channel_names[index],
            "unit": recording.units[index],
            "minimum": float(finite.min()) if finite.size else None,
            "maximum": float(finite.max()) if finite.size else None,
            "mean": float(finite.mean()) if finite.size else None,
            "sd": float(finite.std()) if finite.size else None,
            "missing_samples": sum(stop - start for start, stop in gaps),
            "gaps": len(gaps),
        })
    beats = recording.beat_samples()
    annotations = recording.annotations
    return {
        "id": recording_id,
        "name": recording.name,
        "created_at": now(),
        "digest": digest,
        "origin": recording.origin,
        "source_format": recording.source_format,
        "dataset": dataset,
        "fs": recording.fs,
        "nyquist_hz": recording.fs / 2,
        "n_samples": recording.n_samples,
        "duration_s": recording.duration_s,
        "channels": channels,
        "annotations": None if annotations is None else {
            "source": annotations.source,
            "total": len(annotations.symbols),
            "beats": 0 if beats is None else int(beats.size),
        },
        "start_time_s": recording.start_time_s,
        "has_ground_truth": recording.ground_truth is not None,
        "is_processed": recording.is_processed,
        "warnings": list(recording.warnings),
        "metadata": recording.metadata,
        "provenance": list(recording.provenance),
        "sources": sources,
    }
