"""The numbers printed in the documentation are the output of the example designs."""

import importlib.util
import json
import os
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "run_example", ROOT / "experiments" / "scripts" / "run_experiment.py")
script = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(script)

DATA = os.environ.get("CARDIOSIGNAL_PHYSIONET", "")


def printed_table(
        section: str, page: str = "example_experiment"
) -> dict[tuple[str, str], tuple[float, float, float]]:
    """The first table below a heading: (condition, method) -> mean and confidence limits."""
    text = (ROOT / "documentation" / f"{page}.md").read_text(encoding="utf-8")
    lines = text.split(f"## {section}\n")[1].splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("|"))
    rows = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        rows.append([cell.strip() for cell in line.strip("|").split("|")])
    header, _, *body = rows
    table = {}
    for condition, *cells in body:
        for method, cell in zip(header[1:], cells, strict=True):
            numbers = cell.replace("−", "-").replace("[", "").replace("]", "").replace(",", "")
            mean, low, high = map(float, numbers.split())
            table[condition, method] = (mean, low, high)
    return table


@pytest.mark.parametrize(("design", "section", "units"), [
    ("example_synthetic", "Output on the model signals", 6),
    pytest.param("example_mitdb", "Output on the MIT-BIH recordings", 10, marks=pytest.mark.skipif(
        not DATA, reason="CARDIOSIGNAL_PHYSIONET does not name a folder with mitdb/")),
])
def test_documented_output_is_reproduced(settings, design, section, units):
    document = json.loads(
        (ROOT / "experiments" / "configurations" / f"{design}.json").read_text("utf-8"))
    experiment = script.run(document, settings, Path(DATA).expanduser())
    assert experiment["failed_runs"] == 0

    # Averaged here with pandas, independently of the statistics of the engine.
    runs = pd.read_csv(settings.results / experiment["id"] / "results.csv")
    seeds = runs.groupby(["noise_label", "method", "recording_name"])
    means = seeds.output_snr_improvement_db.mean().groupby(["noise_label", "method"])
    margin = {6: 2.570582, 10: 2.262157}[units]  # Student t, 97.5 %, from a printed table
    printed = printed_table(section)
    assert len(printed) == 9 * 5
    for (condition, method), expected in printed.items():
        values = means.get_group((condition, method))
        assert len(values) == units
        half = margin * values.std() / units**0.5
        measured = (values.mean(), values.mean() - half, values.mean() + half)
        assert measured == pytest.approx(expected, abs=0.0501), (condition, method)


@pytest.mark.parametrize(("design", "section", "page", "condition", "methods"), [
    ("quality_aware_synthetic", "Synthetic signals", "quality_aware_strategy",
     "Changing noise, 6 dB", 5),
    ("adaptive_changing_noise", "Example: noise that changes", "adaptive_algorithms",
     "Muscle noise from 40 to 80 s, 6 dB", 7),
    pytest.param("quality_aware_mitdb", "Held-out MIT-BIH recordings", "quality_aware_strategy",
                 "Changing noise, 0 dB", 5, marks=pytest.mark.skipif(
                     not DATA, reason="CARDIOSIGNAL_PHYSIONET does not name a folder with mitdb/")),
])
def test_one_condition_of_the_larger_designs_is_reproduced(
        settings, design, section, page, condition, methods):
    """The runs of a condition do not depend on the others, so one is enough to notice changes."""
    document = json.loads(
        (ROOT / "experiments" / "configurations" / f"{design}.json").read_text("utf-8"))
    part = document["experiment"]
    part["noise_conditions"] = [item for item in part["noise_conditions"]
                                if item["label"] == condition]
    part |= {"include_clean_condition": False, "store_signals": False}
    part["evaluation"] |= {"metrics": ["snr_db", "snr_improvement_db"]}
    experiment = script.run(document, settings, Path(DATA).expanduser())
    assert experiment["failed_runs"] == 0
    runs = pd.read_csv(settings.results / experiment["id"] / "results.csv")
    means = runs.groupby(["method", "recording_name"]).output_snr_improvement_db.mean()
    printed = {method: values for (label, method), values in printed_table(section, page).items()
               if condition.startswith(label)}
    assert len(printed) == methods
    for method, (mean, _, _) in printed.items():
        assert means[method].mean() == pytest.approx(mean, abs=0.0501), method
