"""Run an experiment described in a JSON file, without the web interface.

    .venv/bin/python experiments/scripts/run_experiment.py \
        experiments/configurations/synthetic_mixed_noise.json

The file has two parts. ``recordings`` gives every recording a short name and says where it
comes from. ``experiment`` is the same configuration that the interface submits, except that
those names take the place of recording identifiers::

    {"recordings": {"a": {"synthetic": {"seed": 1}},
                    "b": {"wfdb": "mitdb/118", "dataset": "mitdb"},
                    "c": {"csv": "mine.csv", "fs": 250}},
     "experiment": {"name": "...", "recordings": [{"recording_id": "a"}], "methods": [...]}}

Relative paths are resolved against ``--data``. Results go to the same project as those of the
interface and appear there. Nothing is downloaded.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pydantic import ValidationError

from backend.app.database.store import Store
from backend.app.errors import NotFoundError
from backend.app.services.experiments import ExperimentService
from backend.app.services.recordings import RecordingService
from backend.app.settings import Settings, load_settings
from research_engine.core import EngineError, InvalidParameterError
from research_engine.experiments import ExperimentConfig


def import_source(recordings: RecordingService, name: str, source: dict[str, Any],
                  data: Path) -> str:
    """Import one recording, or find it if it was imported before. Returns its identifier."""
    options = dict(source)
    kinds = [kind for kind in ("synthetic", "wfdb", "csv") if kind in options]
    if len(kinds) != 1:
        raise InvalidParameterError(
            f"Recording '{name}' needs exactly one of: synthetic, wfdb, csv.")
    kind = kinds[0]
    value = options.pop(kind)
    allowed = {"synthetic": set(), "wfdb": {"dataset", "annotator"},
               "csv": {"fs", "time_unit", "units"}}[kind]
    if unknown := set(options) - allowed:
        raise InvalidParameterError(f"Recording '{name}': unknown options {sorted(unknown)}.")
    if kind == "synthetic":
        return recordings.create_synthetic(value, name)["id"]
    path = (data / value).resolve()
    if kind == "csv":
        if not path.is_file():
            raise InvalidParameterError(f"Recording '{name}': {path} does not exist.")
        return recordings.import_csv(path.name, path.read_bytes(), **options)["id"]
    return recordings.import_wfdb_path(str(path.parent), path.name, options.get("annotator", "atr"),
                                       options.get("dataset"))["id"]


def resolve_names(experiment: dict[str, Any], identifiers: dict[str, str]) -> dict[str, Any]:
    """Replace recording names by identifiers wherever a configuration refers to a recording."""

    def identifier(name: str) -> str:
        if name not in identifiers:
            raise InvalidParameterError(f"'{name}' is not listed under \"recordings\".")
        return identifiers[name]

    resolved = json.loads(json.dumps(experiment))
    for selection in resolved.get("recordings", []):
        for key in ("recording_id", "paired_reference_id"):
            if selection.get(key):
                selection[key] = identifier(selection[key])
    for noise in resolved.get("noise_conditions", []):
        for component in noise.get("components", []):
            parameters = component.get("parameters", {})
            if parameters.get("recording_id"):
                parameters["recording_id"] = identifier(parameters["recording_id"])
    return resolved


def run(document: dict[str, Any], settings: Settings, data: Path) -> dict[str, Any]:
    """Import the recordings, run the experiment and return its stored description."""
    settings.create_directories()
    store = Store(settings.database)
    recordings = RecordingService(settings, store)
    identifiers = {name: import_source(recordings, name, source, data)
                   for name, source in document["recordings"].items()}
    config = ExperimentConfig.model_validate(resolve_names(document["experiment"], identifiers))
    print(f"{config.name}: {config.run_count()} runs", flush=True)
    return ExperimentService(settings, store, recordings).run_now(config)


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("configuration", type=Path, help="JSON file with the design")
    parser.add_argument("--data", type=Path, default=Path.cwd(),
                        help="folder that relative data paths start from (default: current)")
    arguments = parser.parse_args()
    settings = load_settings()
    try:
        document = json.loads(arguments.configuration.read_text(encoding="utf-8"))
        if not isinstance(document, dict) or not {"recordings", "experiment"} <= set(document):
            raise InvalidParameterError('The file needs the parts "recordings" and "experiment".')
        result = run(document, settings, arguments.data)
    except (OSError, json.JSONDecodeError, ValidationError, EngineError, NotFoundError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    folder = settings.results / result["id"]
    print(f"{result['id']} {result['status']}: {result['finished_runs']} runs, "
          f"{result['failed_runs']} failed\n{folder}")
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
