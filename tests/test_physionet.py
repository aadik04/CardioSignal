"""Checks against the real MIT-BIH databases, run only where they are available.

    CARDIOSIGNAL_PHYSIONET=~/data .venv/bin/python -m pytest tests/test_physionet.py

The folder must contain ``nstdb/`` and ``mitdb/``. Nothing is downloaded.
"""

import os
from pathlib import Path

import numpy as np
import pytest

from research_engine.core import NORMAL_BEAT_SYMBOLS
from research_engine.data import list_records, load_wfdb
from research_engine.experiments import build_condition
from research_engine.experiments.config import RecordingSelection
from research_engine.noise_models.mixer import snr_db

ROOT = Path(os.environ.get("CARDIOSIGNAL_PHYSIONET", "")).expanduser()
FS = 360
NOISY = slice(300 * FS, 420 * FS)
LEVELS = {"24": 24, "18": 18, "12": 12, "06": 6, "00": 0, "_6": -6}

pytestmark = pytest.mark.skipif(
    not os.environ.get("CARDIOSIGNAL_PHYSIONET"),
    reason="CARDIOSIGNAL_PHYSIONET does not name a folder with nstdb/ and mitdb/",
)


def test_all_records_load():
    ecg = [load_wfdb(ROOT / "mitdb", name) for name in list_records(ROOT / "mitdb")]
    assert len(ecg) == 48
    assert {(r.fs, r.n_samples, r.n_channels, r.units) for r in ecg} == {
        (360.0, 650000, 2, ("mV", "mV"))}
    assert not any(np.isnan(r.signals).any() for r in ecg)
    assert sum(r.beat_samples().size for r in ecg) == 109494


def test_noise_records_are_uncalibrated():
    for name in ("bw", "em", "ma"):
        assert load_wfdb(ROOT / "nstdb", name).units == ("unknown", "unknown")


@pytest.mark.parametrize("source", ["118", "119"])
@pytest.mark.parametrize("level", LEVELS)
def test_published_construction_and_snr(source, level):
    """Every record is its original, a constant and scaled ``em`` noise at the stated SNR."""
    records = {"clean": load_wfdb(ROOT / "mitdb", source),
               "noisy": load_wfdb(ROOT / "nstdb", f"{source}e{level}")}
    noise = load_wfdb(ROOT / "nstdb", "em")
    beats = records["clean"].beat_samples(NORMAL_BEAT_SYMBOLS)
    for channel in (0, 1):
        clean = records["clean"].channel(channel)
        difference = records["noisy"].channel(channel) - clean
        np.testing.assert_allclose(difference[: 300 * FS], -5.12, atol=1e-9)
        # After each noisy interval the record stays at the last level of the noise.
        for start in range(422, 1740, 240):
            assert np.ptp(difference[start * FS : (start + 116) * FS]) < 1e-9
        em = noise.channel(channel)
        gain, offset = np.polyfit(em[NOISY], difference[NOISY], 1)
        assert np.std(difference[NOISY] - gain * em[NOISY] - offset) < 0.003  # rounding, in mV
        # nst measures the first 300 normal beats and the first 300 s of the noise record.
        measured = snr_db(clean, gain * em, FS, "qrs_amplitude", beats)
        assert measured == pytest.approx(LEVELS[level], abs=0.2)
    selection = RecordingSelection(recording_id="noisy", paired_reference_id="clean", end_s=300)
    note = build_condition(selection, None, 1, records.__getitem__).notes[0]
    assert "constant level of -5.12 mV" in note
    assert "100.0 % of this segment" in note
    assert "56." in note  # 1020 of 1805 s are free of noise
