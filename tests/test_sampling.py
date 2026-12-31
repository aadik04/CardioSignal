import numpy as np
import pytest

from research_engine.core import (
    InvalidParameterError,
    InvalidSignalError,
    SamplingError,
    as_signal,
    check_sampling_frequency,
    segment_bounds,
)
from research_engine.preprocessing import handle_missing, missing_runs, resample


def test_resampling_preserves_a_sinusoid():
    fs_in, fs_out = 360.0, 250.0
    x = np.sin(2 * np.pi * 10 * np.arange(7200) / fs_in)
    y = resample(x, fs_in, fs_out)
    assert y.size == 5000
    expected = np.sin(2 * np.pi * 10 * np.arange(5000) / fs_out)
    assert np.max(np.abs(y - expected)[250:-250]) < 2e-3


def test_downsampling_does_not_alias():
    x = np.sin(2 * np.pi * 150 * np.arange(7200) / 360.0)  # above the new Nyquist of 90 Hz
    assert np.max(np.abs(resample(x, 360.0, 180.0)[200:-200])) < 2e-2


def test_irrational_ratio_is_refused():
    with pytest.raises(SamplingError):
        resample(np.ones(1000), 360.0, 123.4567)


@pytest.mark.parametrize("fs", [None, 0, -1, float("nan"), float("inf"), "360", True])
def test_invalid_sampling_frequency(fs):
    with pytest.raises(SamplingError):
        check_sampling_frequency(fs)


def test_segments_are_half_open():
    assert segment_bounds(3600, 360, 1.0, 2.0) == (360, 720)
    assert segment_bounds(3600, 360, None, None) == (0, 3600)


@pytest.mark.parametrize(("start", "end"), [(-1, 2), (0, 11), (5, 5), (6, 5), (0, 0.001)])
def test_invalid_segments(start, end):
    with pytest.raises(InvalidParameterError):
        segment_bounds(3600, 360, start, end)


def test_as_signal_copies_and_rejects():
    x = np.arange(5.0)
    as_signal(x)[0] = 99
    assert x[0] == 0
    for bad in ([1.0, np.nan], [1.0, np.inf], [[1.0, 2.0]], [1.0]):
        with pytest.raises(InvalidSignalError):
            as_signal(bad)


def test_missing_data_policies():
    x = np.arange(100.0)
    x[10:13] = np.nan
    assert missing_runs(x) == [(10, 13)]
    with pytest.raises(InvalidSignalError, match="3 missing"):
        handle_missing(x, 100.0)
    filled, count = handle_missing(x, 100.0, "interpolate", max_gap_s=0.05)
    assert count == 3
    assert filled == pytest.approx(np.arange(100.0))
    assert np.isnan(x[10])  # the input is untouched
    with pytest.raises(InvalidSignalError, match="longer"):
        handle_missing(x, 100.0, "interpolate", max_gap_s=0.02)
    x[0] = np.nan
    with pytest.raises(InvalidSignalError, match="edge"):
        handle_missing(x, 100.0, "interpolate")
