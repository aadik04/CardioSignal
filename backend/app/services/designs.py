"""Saved designs, and designs as files that work in another project.

A design refers to recordings by identifiers, which exist in one project only. In a file every
recording has a readable name and a *source* that says how to obtain it::

    {"synthetic": {...}}                     generated again from its parameters
    {"wfdb": "mitdb/100", "dataset": "mitdb"}    a record of a local database folder
    {"csv": "mine.csv", "fs": 250}           a local file
    {"digest": "...", "name": "..."}         a recording that the project must already hold

The same files are read by ``experiments/scripts/run_experiment.py``. A file contains no samples.
"""

from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from research_engine import __version__
from research_engine.core import InvalidParameterError
from research_engine.data import generate_ecg
from research_engine.experiments import ExperimentConfig, resolve_design

from ..database.store import Store, now
from ..errors import ConflictError, NotFoundError
from .recordings import RecordingService

FORMAT = "cardiosignal-design"
FORMAT_VERSION = 1

_OPTIONS = {"synthetic": {"digest", "name"}, "wfdb": {"dataset", "annotator"},
            "csv": {"fs", "time_unit", "units"}, "digest": {"name", "dataset", "units", "beats"}}
#: Options that are not text, with the type they need.
_OPTION_TYPES = {"fs": (int, float), "units": (str, list), "beats": int}


def map_recordings(experiment: dict[str, Any], translate: Callable[[str], str]) -> dict[str, Any]:
    """Copy a configuration with every reference to a recording translated.

    Parts of the wrong type are left as they are. The configuration model names them.
    """
    result = json.loads(json.dumps(experiment))

    def objects(owner: dict[str, Any], key: str) -> list[dict[str, Any]]:
        items = owner.get(key)
        return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []

    def replace(owner: Any, key: str) -> None:
        if isinstance(owner, dict) and isinstance(owner.get(key), str) and owner[key]:
            owner[key] = translate(owner[key])

    for selection in objects(result, "recordings"):
        replace(selection, "recording_id")
        replace(selection, "paired_reference_id")
    for noise in objects(result, "noise_conditions"):
        for component in objects(noise, "components"):
            replace(component.get("parameters"), "recording_id")
    return result


def resolve_names(experiment: dict[str, Any], identifiers: dict[str, str]) -> dict[str, Any]:
    """Replace the names of a design file by identifiers."""

    def identifier(name: str) -> str:
        if name not in identifiers:
            raise InvalidParameterError(f"'{name}' is not listed under \"recordings\".")
        return identifiers[name]

    return map_recordings(experiment, identifier)


def _identifying(about: dict[str, Any]) -> dict[str, Any]:
    """What tells recordings with the same samples apart in a design file."""
    annotations = about["annotations"]
    return {"name": about["name"], "dataset": about["dataset"],
            "units": [channel["unit"] for channel in about["channels"]],
            "beats": annotations["beats"] if annotations else 0}


def find_or_import(recordings: RecordingService, name: str, source: Any,
                   data: Path | None) -> str:
    """Identifier of the recording that a source describes.

    Files are only imported if ``data``, the folder that relative paths start from, is given.
    Without it the recording must already be in the project.
    """
    kinds = [kind for kind in ("synthetic", "wfdb", "csv")
             if isinstance(source, dict) and kind in source]
    if not kinds and isinstance(source, dict) and "digest" in source:
        kinds = ["digest"]
    if len(kinds) != 1:
        raise InvalidParameterError(
            f"Recording '{name}' needs exactly one of: synthetic, wfdb, csv, digest.")
    kind = kinds[0]
    options = {key: value for key, value in source.items() if key != kind}
    value = source[kind]
    if unknown := set(options) - _OPTIONS[kind]:
        raise InvalidParameterError(f"Recording '{name}': unknown options {sorted(unknown)}.")
    if not isinstance(value, dict if kind == "synthetic" else str):
        wanted = "an object with parameters" if kind == "synthetic" else "text"
        raise InvalidParameterError(f"Recording '{name}': '{kind}' must be {wanted}.")
    for key, option in options.items():
        if option is not None and (isinstance(option, bool)
                                   or not isinstance(option, _OPTION_TYPES.get(key, str))):
            raise InvalidParameterError(f"Recording '{name}': '{key}' has the wrong type.")
    if kind == "digest":
        known = recordings.with_digest(value)
        if not known:
            raise NotFoundError(
                f"This project has no recording with the data of '{options.get('name', name)}'. "
                "Import it first. The design file holds no samples.")
        # The same samples may be stored more than once, for instance with a corrected unit.
        for key, wanted in options.items():
            known = [item for item in known if _identifying(item)[key] == wanted] or known
        return known[0]["id"]
    if kind == "synthetic":
        title = options.get("name", name)
        digest = generate_ecg(value, name=title).digest()
        if options.get("digest") not in (None, digest):
            raise ConflictError(
                f"The generator of this version makes another signal for '{name}' than the one "
                "the design was made with.")
        return recordings.create_synthetic(value, title)["id"]
    if data is None:
        wanted = Path(str(value)).name if kind == "wfdb" else Path(str(value)).stem
        matches = [item for item in recordings.all() if item["name"] == wanted
                   and item["dataset"] == options.get("dataset")
                   and item["source_format"] not in ("noise_injection", "processing")]
        if len(matches) != 1:
            where = f" of {options['dataset']}" if options.get("dataset") else ""
            if matches:
                raise ConflictError(
                    f"The design needs '{wanted}'{where}, and the project has {len(matches)} "
                    "recordings with this name. Which one is meant cannot be told. Delete the "
                    "others, or choose the recording in the Experiment Center.")
            raise NotFoundError(
                f"The design needs '{wanted}'{where}, and the project has no such recording. "
                "Import it first under 'Add recording'.")
        return matches[0]["id"]
    path = (data / value).resolve()
    if kind == "csv":
        if not path.is_file():
            raise InvalidParameterError(f"Recording '{name}': {path} does not exist.")
        return recordings.import_csv(path.name, path.read_bytes(), **options)["id"]
    return recordings.import_wfdb_path(str(path.parent), path.name, options.get("annotator", "atr"),
                                       options.get("dataset"))["id"]


def check_names(config: ExperimentConfig) -> None:
    """Refuse names of blanks only. Stored experiments may have them, so the model allows them."""
    for title, name in (("The experiment", config.name),
                        *(("A method", item.label) for item in config.methods),
                        *(("A noise condition", item.label) for item in config.noise_conditions)):
        if not name.strip():
            raise InvalidParameterError(f"{title} needs a name that is not blank.")


def read_design(document: Any, recordings: RecordingService,
                data: Path | None = None) -> ExperimentConfig:
    """Turn a design file into a configuration for this project."""
    if not isinstance(document, dict) or not {"recordings", "experiment"} <= set(document):
        raise InvalidParameterError('The file needs the parts "recordings" and "experiment".')
    if document.get("format", FORMAT) != FORMAT:
        raise InvalidParameterError("The file is not a design of CardioSignal.")
    if document.get("format_version", FORMAT_VERSION) != FORMAT_VERSION:
        raise InvalidParameterError("The file was written by a later version of CardioSignal.")
    if not isinstance(document["recordings"], dict) or not isinstance(
            document["experiment"], dict):
        raise InvalidParameterError('"recordings" and "experiment" must be objects.')
    # The design is checked first, so that a faulty file leaves no recordings behind.
    ExperimentConfig.model_validate(
        resolve_names(document["experiment"], {name: name for name in document["recordings"]}))
    identifiers = {name: find_or_import(recordings, name, source, data)
                   for name, source in document["recordings"].items()}
    return ExperimentConfig.model_validate(resolve_names(document["experiment"], identifiers))


def write_design(config: dict[str, Any], recordings: RecordingService) -> str:
    """A design as a file, with sources instead of identifiers."""
    names: dict[str, str] = {}
    sources: dict[str, Any] = {}

    def name_of(identifier: str) -> str:
        if identifier in names:
            return names[identifier]
        about = recordings.describe(identifier)
        name, number = about["name"], 2
        while name in sources:
            name, number = f"{about['name']} ({number})", number + 1
        if about["source_format"] == "synthetic":
            sources[name] = {"synthetic": about["metadata"]["parameters"], "name": about["name"],
                             "digest": about["digest"]}
        else:
            facts = _identifying(about)
            if len(recordings.with_digest(about["digest"])) == 1:
                facts = {key: facts[key] for key in ("name", "dataset")}
            sources[name] = {"digest": about["digest"], **facts}
        names[identifier] = name
        return name

    experiment = map_recordings(config, name_of)
    return json.dumps({
        "format": FORMAT, "format_version": FORMAT_VERSION, "software_version": __version__,
        "note": "Load this file under Experiment Center, or run it with "
                "experiments/scripts/run_experiment.py. It contains no samples.",
        "recordings": sources, "experiment": experiment,
    }, indent=2, allow_nan=False, ensure_ascii=False)


class DesignService:
    """Named designs that can be changed and deleted. Experiments keep their own copy."""

    def __init__(self, store: Store, recordings: RecordingService) -> None:
        self._store = store
        self._recordings = recordings
        self._lock = threading.Lock()

    def all(self) -> list[dict[str, Any]]:
        return self._store.designs()

    def get(self, design_id: str) -> dict[str, Any]:
        design = self._store.design(design_id)
        if design is None:
            raise NotFoundError(f"Design {design_id} does not exist.")
        return design

    def save(self, config: ExperimentConfig, design_id: str | None = None) -> dict[str, Any]:
        """Store a design under its name, as a new one or in place of ``design_id``."""
        if design_id is not None:
            self.get(design_id)
        check_names(config)
        name = config.name
        # Complete settings, so that a later change of a default does not change the design.
        content = resolve_design(config).model_dump(mode="json")
        with self._lock:  # two requests at once must not both find the name free
            if any(item["name"] == name and item["id"] != design_id for item in self.all()):
                raise ConflictError(
                    f"A design named '{name}' already exists. Choose another name.")
            if design_id is None:
                design_id, moment = f"des_{uuid.uuid4().hex[:12]}", now()
                self._store.add_design({"id": design_id, "name": name, "created_at": moment,
                                        "updated_at": moment, "config": content})
            else:
                self._store.update_design(design_id, name, content)
        return self.get(design_id)

    def delete(self, design_id: str) -> None:
        self.get(design_id)
        self._store.remove_design(design_id)

    def export(self, design_id: str) -> str:
        return write_design(self.get(design_id)["config"], self._recordings)
