import numpy as np
import pytest

from research_engine.core import InvalidParameterError
from research_engine.visualization import Trace, minmax_indices, waveform_figure


def test_decimation_keeps_every_extreme(ecg):
    x = ecg.channel(0)
    index = minmax_indices(x, 400)
    assert index.size <= 400
    assert (np.diff(index) > 0).all()
    assert (x[index].max(), x[index].min()) == (x.max(), x.min())
    for beat in ecg.beat_samples()[1:-1]:
        near = index[np.abs(index - beat) <= 60]
        assert x[near].max() == pytest.approx(x[beat - 5 : beat + 6].max())


def test_short_signals_are_untouched():
    assert minmax_indices(np.arange(10.0), 100).tolist() == list(range(10))
    with pytest.raises(InvalidParameterError):
        minmax_indices(np.arange(10.0), 2)


def test_gaps_stay_visible():
    x = np.arange(1000.0)
    x[400:600] = np.nan
    assert np.isnan(x[minmax_indices(x, 100)]).any()


@pytest.mark.parametrize(("kind", "magic"), [("pdf", b"%PDF"), ("svg", b"<?xml"),
                                             ("png", b"\x89PNG")])
def test_figure_formats(ecg, kind, magic):
    x = ecg.channel(0)
    traces = [Trace("Reference", x, "#00b894"), Trace("Output", 0.9 * x, "#257de0")]
    assert waveform_figure(traces, 360.0, "mV", file_format=kind).startswith(magic)
