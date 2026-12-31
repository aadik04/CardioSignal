"""The command-line runner and the example designs."""

import importlib.util
import json
from pathlib import Path

import pytest

from backend.app.services.designs import resolve_names
from backend.app.settings import Settings
from research_engine.core import InvalidParameterError
from research_engine.experiments import ExperimentConfig

ROOT = Path(__file__).resolve().parents[2] / "experiments"
SPEC = importlib.util.spec_from_file_location("run_experiment",
                                              ROOT / "scripts" / "run_experiment.py")
script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(script)

EXAMPLES = sorted((ROOT / "configurations").glob("*.json"))
DESIGN = {"name": "script", "recordings": [{"recording_id": "a"}],
          "noise_conditions": [{"components": [{"type": "gaussian"}]}],
          "methods": [{"label": "Notch", "steps": [{"algorithm": "notch"}]}]}


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda path: path.stem)
def test_examples_are_valid_designs(path):
    document = json.loads(path.read_text(encoding="utf-8"))
    names = {name: f"rec_{index}" for index, name in enumerate(document["recordings"])}
    config = ExperimentConfig.model_validate(resolve_names(document["experiment"], names))
    assert config.run_count() > 0
    assert all(item.recording_id.startswith("rec_") for item in config.recordings)


def test_script_stores_results_like_the_interface(settings: Settings, wfdb_files, tmp_path):
    document = {
        "recordings": {"a": {"synthetic": {"duration_s": 10}},
                       "b": {"wfdb": f"{wfdb_files.name}/100", "dataset": "mitdb"}},
        "experiment": DESIGN | {"recordings": [{"recording_id": "a"}, {"recording_id": "b"}]},
    }
    first = script.run(document, settings, tmp_path)
    second = script.run(document, settings, tmp_path)
    assert first["status"] == second["status"] == "completed"
    assert first["id"] != second["id"]
    # Known recordings are found again, so both experiments have the same content.
    assert first["config_digest"] == second["config_digest"]
    for experiment in (first, second):
        assert (settings.results / experiment["id"] / "results.csv").is_file()


@pytest.mark.parametrize(("source", "message"), [
    ({}, "exactly one of"),
    ({"synthetic": {}, "csv": "x.csv"}, "exactly one of"),
    ({"csv": "missing.csv"}, "does not exist"),
    ({"synthetic": {}, "fs": 250}, "unknown options"),
])
def test_script_explains_bad_sources(settings, tmp_path, source, message):
    with pytest.raises(InvalidParameterError, match=message):
        script.run({"recordings": {"a": source}, "experiment": DESIGN}, settings, tmp_path)


def test_script_rejects_unlisted_names():
    with pytest.raises(InvalidParameterError, match="not listed"):
        resolve_names(DESIGN, {"b": "rec_1"})
