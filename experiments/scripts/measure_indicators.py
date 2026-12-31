"""Measure quality indicators on recordings as they are and after noise was added.

    .venv/bin/python experiments/scripts/measure_indicators.py --data ~/data

This is how the limits of the quality-aware strategy were chosen. A limit is the value that 5 % of
the segments of the development recordings exceed *without* added noise. It says what is unusual
there, not what is bad. The second table shows how often noise of a known level exceeds it.

The records come from ``experiments/mitdb_split.json``. Nothing is stored or
downloaded.
"""

from __future__ import annotations

import argparse
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402

from research_engine import components  # noqa: E402, F401  (registers the noise models)
from research_engine.core import ALGORITHMS  # noqa: E402
from research_engine.data import load_wfdb  # noqa: E402
from research_engine.noise_models import NoiseConfig, inject_noise  # noqa: E402
from research_engine.quality_assessment import QualityConfig, quality_windows  # noqa: E402

INDICATORS = ("baseline_ratio", "step_ratio", "broadband_ratio", "mains_excess_db", "mains_ratio",
              "flat_fraction", "clipped_fraction", "slope_ratio")
NOISE = ("baseline_wander", "powerline", "emg", "electrode_motion")
LEVELS_DB = (18, 12, 6, 0)
Values = dict[str, list[float]]


def measure(record: str, folder: Path, start_s: float, end_s: float,
            window_s: float) -> dict[str, Values]:
    """Indicators of one record, by condition. The first channel is used."""
    recording = load_wfdb(folder / "mitdb", record)
    fs = recording.fs
    clean = recording.channel(0)[round(start_s * fs) : round(end_s * fs)]
    # Windows without overlap, so that no sample counts twice.
    config = QualityConfig(window_s=window_s, step_s=window_s)
    signals = {"none": clean}
    for kind in NOISE:
        for level in LEVELS_DB:
            noise = NoiseConfig(label=kind, components=[{"type": kind}], target_snr_db=level)
            signals[f"{kind} {level}"] = inject_noise(clean, fs, noise, int(record)).noisy
    return {
        name: {indicator: [window.features[indicator] for window in windows]
               for indicator in INDICATORS}
        for name, windows in ((name, quality_windows(x, fs, config))
                              for name, x in signals.items())
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--data", type=Path, required=True, help="folder that contains mitdb/")
    parser.add_argument("--start", type=float, default=300.0, help="begin in s (default 300)")
    parser.add_argument("--end", type=float, default=600.0, help="end in s (default 600)")
    parser.add_argument("--window", type=float, default=None, help="segment length in s "
                        "(default: that of the strategy)")
    options = parser.parse_args()
    strategy = ALGORITHMS.get("quality_aware").resolve({})
    window = options.window or strategy["window_s"]
    records = json.loads(
        (ROOT / "experiments/mitdb_split.json").read_text())["development"]
    work = partial(measure, folder=options.data.expanduser(), start_s=options.start,
                   end_s=options.end, window_s=window)
    with ProcessPoolExecutor() as pool:
        results = list(pool.map(work, records))

    def collect(condition: str, indicator: str) -> np.ndarray:
        return np.array([value for result in results for value in result[condition][indicator]])

    limits = {
        "baseline_ratio": strategy["drift_limit"], "step_ratio": strategy["step_limit"],
        "broadband_ratio": strategy["broadband_limit"],
        "mains_excess_db": strategy["mains_excess_db"], "mains_ratio": strategy["mains_share"],
        "flat_fraction": strategy["flat_limit"], "clipped_fraction": strategy["clipped_limit"],
    }
    count = collect("none", INDICATORS[0]).size
    print(f"{len(records)} development records, {count} segments of {window:g} s\n")
    print("| Indicator | Median | 95th percentile | 99th percentile | Limit of the strategy |")
    print("|---|---|---|---|---|")
    for indicator in INDICATORS:
        values = np.percentile(collect("none", indicator), [50, 95, 99])
        limit = f"{limits[indicator]:g}" if indicator in limits else "none"
        print(f"| {indicator} | " + " | ".join(f"{value:.3g}" for value in values)
              + f" | {limit} |")
    rules = {"Mains": ("mains_excess_db", "mains_ratio"), "Drift": ("baseline_ratio",),
             "Broadband": ("broadband_ratio",), "Abrupt change": ("step_ratio",)}
    print("\nShare of segments in % for which a rule holds\n")
    print("| Added noise | " + " | ".join(rules) + " |")
    print("|---|" + "---|" * len(rules))
    for condition in results[0]:
        shares = [np.mean(np.all([collect(condition, item) > limits[item] for item in items],
                                 axis=0)) for items in rules.values()]
        print(f"| {condition} | " + " | ".join(f"{100 * share:.0f}" for share in shares) + " |")


if __name__ == "__main__":
    main()
