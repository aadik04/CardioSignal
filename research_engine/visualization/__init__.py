"""Display decimation and publication figures."""

from .decimate import minmax_indices
from .figures import MEDIA_TYPES, FigureFormat, Trace, waveform_figure
from .summary_figures import SummaryKind, summary_figure

__all__ = ["MEDIA_TYPES", "FigureFormat", "SummaryKind", "Trace", "minmax_indices",
           "summary_figure", "waveform_figure"]
