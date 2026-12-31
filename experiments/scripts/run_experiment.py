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

Designs that the interface exports have the same form and work here as well. Relative paths are
resolved against ``--data``. Results go to the same project as those of the interface and appear
there. Nothing is downloaded.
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
from backend.app.errors import ConflictError, NotFoundError
from backend.app.services.designs import read_design
from backend.app.services.experiments import ExperimentService
from backend.app.services.recordings import RecordingService
from backend.app.settings import Settings, load_settings
from research_engine.core import EngineError


def run(document: dict[str, Any], settings: Settings, data: Path) -> dict[str, Any]:
    """Import the recordings, run the experiment and return its stored description."""
    settings.create_directories()
    store = Store(settings.database)
    recordings = RecordingService(settings, store)
    config = read_design(document, recordings, data)
    service = ExperimentService(settings, store, recordings)
    for remark in service.review(config)["remarks"]:
        print(f"{remark['kind'].capitalize()}: {remark['text']}", flush=True)
    print(f"{config.name}: {config.run_count()} runs", flush=True)
    return service.run_now(config)


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("configuration", type=Path, help="JSON file with the design")
    parser.add_argument("--data", type=Path, default=Path.cwd(),
                        help="folder that relative data paths start from (default: current)")
    arguments = parser.parse_args()
    settings = load_settings()
    try:
        document = json.loads(arguments.configuration.read_text(encoding="utf-8"))
        result = run(document, settings, arguments.data)
    except (OSError, json.JSONDecodeError, ValidationError, EngineError, NotFoundError,
            ConflictError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2
    folder = settings.results / result["id"]
    print(f"{result['id']} {result['status']}: {result['finished_runs']} runs, "
          f"{result['failed_runs']} failed\n{folder}")
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
