"""Publication figures drawn with Matplotlib from full-resolution data."""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np
from matplotlib.axes import Axes
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from ..core import FloatArray
from ..evaluation import power_spectral_density

FigureFormat = Literal["pdf", "svg", "png"]
MEDIA_TYPES: dict[str, str] = {
    "pdf": "application/pdf", "svg": "image/svg+xml", "png": "image/png",
}
INK, MUTED, GRID = "#191919", "#666666", "#dddddd"


@dataclass(frozen=True)
class Trace:
    label: str
    values: FloatArray
    colour: str


def new_figure(width: float, height: float) -> Figure:
    """Figure without ``pyplot``, which keeps global state and is not thread-safe."""
    figure = Figure(figsize=(width, height), layout="constrained")
    FigureCanvasAgg(figure)
    return figure


def style(axis: Axes) -> None:
    axis.tick_params(labelsize=7, colors=MUTED)
    axis.grid(True, color=GRID, linewidth=0.4)
    axis.set_axisbelow(True)
    for side in ("top", "right"):
        axis.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axis.spines[side].set_color(MUTED)


def render(figure: Figure, caption: str, file_format: FigureFormat) -> bytes:
    if caption:
        figure.supxlabel(caption, fontsize=6, color=MUTED, wrap=True)
    buffer = io.BytesIO()
    # Fixed metadata keeps repeated exports of the same data identical.
    metadata = {"pdf": {"CreationDate": None}, "svg": {"Date": None}}.get(file_format)
    figure.savefig(buffer, format=file_format, dpi=300, metadata=metadata)
    return buffer.getvalue()


def waveform_figure(
    traces: Sequence[Trace], fs: float, unit: str, *, start_s: float = 0.0, caption: str = "",
    file_format: FigureFormat = "pdf",
) -> bytes:
    """One panel per trace on a shared scale, followed by the Welch spectra of all traces.

    Panels share limits so amplitudes can be compared by eye.
    """
    n = len(traces)
    figure = new_figure(7.0, 1.35 * n + 2.6)
    axes = figure.subplots(n + 1, 1, height_ratios=[1.0] * n + [1.7])
    label = "" if unit == "unknown" else f" ({unit})"
    low = min(float(np.min(trace.values)) for trace in traces)
    high = max(float(np.max(trace.values)) for trace in traces)
    pad = 0.05 * (high - low or 1.0)
    for index, (axis, trace) in enumerate(zip(axes[:n], traces, strict=True)):
        t = start_s + np.arange(trace.values.size) / fs
        axis.plot(t, trace.values, color=trace.colour, linewidth=0.7)
        axis.set_xlim(t[0], t[-1])
        axis.set_ylim(low - pad, high + pad)
        axis.set_title(trace.label, loc="left", fontsize=8, color=INK)
        if index < n - 1:
            axis.set_xticklabels([])
        else:
            axis.set_xlabel("Time (s)", fontsize=8)
    axes[n // 2].set_ylabel(f"Amplitude{label}", fontsize=8)
    spectrum_axis = axes[n]
    peak = 0.0
    for trace in traces:
        psd = power_spectral_density(trace.values, fs)
        peak = max(peak, float(np.max(psd.values)))
        positive = psd.values > 0
        spectrum_axis.semilogy(psd.frequencies[positive], psd.values[positive],
                               color=trace.colour, linewidth=0.9, label=trace.label)
    if peak > 0:
        # 100 dB of range; values far below the peak are rounding residue, not signal.
        spectrum_axis.set_ylim(peak * 1e-10, peak * 3)
    spectrum_axis.set_xlim(0, fs / 2)
    spectrum_axis.set_xlabel("Frequency (Hz)", fontsize=8)
    spectrum_axis.set_ylabel(
        "PSD (1/Hz)" if unit == "unknown" else f"PSD ({unit}²/Hz)", fontsize=8
    )
    spectrum_axis.legend(fontsize=7, frameon=False)
    for axis in axes:
        style(axis)
    return render(figure, caption, file_format)
