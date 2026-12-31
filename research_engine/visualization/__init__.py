"""Display decimation and publication figures."""

from .decimate import minmax_indices
from .figures import MEDIA_TYPES, FigureFormat, Trace, waveform_figure

__all__ = ["MEDIA_TYPES", "FigureFormat", "Trace", "minmax_indices", "waveform_figure"]
