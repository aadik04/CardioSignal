"""Signals with analytically known properties."""

from __future__ import annotations

import numpy as np
import pytest

import research_engine.components  # noqa: F401  (registers every algorithm)
from research_engine.data import generate_ecg


@pytest.fixture
def ecg():
    """30 s synthetic ECG at 360 Hz with exact beat times."""
    return generate_ecg({"duration_s": 30.0, "seed": 7})


@pytest.fixture
def rng():
    return np.random.default_rng(12345)


def sinusoid(frequency, amplitude=1.0, fs=360.0, duration=10.0, phase=0.0):
    t = np.arange(round(duration * fs)) / fs
    return amplitude * np.sin(2 * np.pi * frequency * t + phase)
