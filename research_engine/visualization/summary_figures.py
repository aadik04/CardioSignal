"""Publication figures of a summarised metric, one panel per condition or series.

Every kind of figure shows what the statistics are based on: independent recordings, or noise
seeds if there is only one. The number of them is printed in the figure.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal

import numpy as np
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties
from matplotlib.textpath import TextToPath

from ..core import InvalidParameterError
from ..evaluation import EVIDENCE_CATEGORIES, Summary
from ..experiments.analysis import INPUT_ROW, ConditionSummary, MethodSummary, MetricAnalysis
from .figures import (
    INK,
    MUTED,
    TICK_SIZE,
    FigureFormat,
    new_figure,
    plain,
    render,
    shortened,
    style,
)

SummaryKind = Literal["points", "bars", "box", "lines", "types"]

#: Same order and hues as the interface in its light theme. A method keeps its colour.
_COLOURS = ("#257de0", "#f2a600", "#ee7fac", "#6a4ce2", "#ec4647", "#5d7a96")
_MARKERS = ("o", "s", "D", "^", "v", "X")
_INPUT_COLOUR = "#76828e"
#: Fewer values do not have meaningful quartiles; the values themselves are shown.
BOX_MINIMUM = 5
_MOST_PANELS = 24
#: Degrees by which the names of the methods are turned.
_SLANT = 35
_WIDTH = 7.0


def _look(index: int) -> tuple[str, str]:
    """Colour and marker. Beyond five methods the marker carries the identity."""
    return ((_COLOURS[index], "o") if index < 5
            else (_COLOURS[5], _MARKERS[1 + (index - 5) % 5]))


def _bar_error(summary: Summary) -> tuple[float, float]:
    if summary.ci_low is None or summary.ci_high is None:
        return 0.0, 0.0
    return summary.mean - summary.ci_low, summary.ci_high - summary.mean


def _title(group: ConditionSummary, several_categories: bool) -> str:
    label = plain(group.noise_label, 28)
    if not several_categories:
        return label
    return f"{label} (category {EVIDENCE_CATEGORIES[group.category]['number']})"


def _grid(panels: int, columns: int, height: float) -> tuple[Figure, list[Axes]]:
    if panels > _MOST_PANELS:
        raise InvalidParameterError(
            f"The figure would have {panels} panels, more than the {_MOST_PANELS} that fit on a "
            "page. Select fewer conditions.")
    columns = min(columns, panels)
    rows = math.ceil(panels / columns)
    figure = new_figure(_WIDTH, height * rows + 0.9)
    axes = figure.subplots(rows, columns, squeeze=False, sharey=True).ravel().tolist()
    for axis in axes[panels:]:
        axis.set_visible(False)
    return figure, axes[:panels]


def _values(item: MethodSummary) -> np.ndarray:
    return np.array([entry.value for entry in item.values])


def summary_figure(analysis: MetricAnalysis, kind: SummaryKind, *, caption: str = "",
                   file_format: FigureFormat = "pdf") -> bytes:
    """Draw one metric. A kind that would mislead for this metric is refused with the reason."""
    if kind == "bars" and not analysis.metric.meaningful_zero:
        raise InvalidParameterError(
            f"The zero of {analysis.metric.name} has no special meaning, so the length of a bar "
            "would mislead. Choose points instead.")
    shown = [group for group in analysis.conditions
             if any(item.summary for item in group.methods)]
    if not shown:
        raise InvalidParameterError(f"{analysis.metric.name} has no values in this selection.")
    methods = [item.method for item in analysis.conditions[0].methods]
    draw = {"lines": _lines, "types": _types}.get(kind)
    figure, axes = (draw(analysis, shown, methods) if draw
                    else _per_condition(analysis, shown, methods, kind))
    for axis in axes:
        style(axis)
    counts = sorted({item.summary.n for group in shown for item in group.methods if item.summary})
    number = str(counts[0]) if len(counts) == 1 else f"{counts[0]} to {counts[-1]}"
    bases = dict.fromkeys("independent recordings" if group.unit == "recording"
                          else "noise seeds on one recording" for group in shown)
    meaning = (f"Points: single units. Boxes, from {BOX_MINIMUM} units on: median and quartiles, "
               "whiskers: range. " if kind == "box" else
               f"Mean with {100 * analysis.confidence:g} % confidence interval. ")
    categories = " / ".join(
        EVIDENCE_CATEGORIES[key]["name"] for key in dict.fromkeys(g.category for g in shown))
    return render(figure, f"{meaning}n = {number} {' or '.join(bases)}. {categories}. {caption}",
                  file_format)


def _unit(analysis: MetricAnalysis, shown: Sequence[ConditionSummary]) -> str:
    unit = analysis.metric.unit
    if unit == "signal":
        units = {group.signal_unit for group in shown if group.signal_unit}
        unit = units.pop() if len(units) == 1 else "signal units"
        unit = "" if unit == "unknown" else plain(unit)
    return f"{analysis.metric.name} ({unit})" if unit else analysis.metric.name


def _room(names: Sequence[str], columns: int) -> tuple[int, float]:
    """Columns and height of a panel in inches that leave space for the slanted names."""
    font = FontProperties(size=TICK_SIZE)
    # Points, as measured by the font itself. The names are plain text, not formulas.
    measure = TextToPath().get_text_width_height_descent
    widest = max(measure(name.replace(r"\$", "$"), font, False)[0] for name in names) / 72
    slant = math.radians(_SLANT)
    # At least 1.2 inches of every column belong to the axes.
    columns = max(1, min(columns, int(_WIDTH / (widest * math.cos(slant) + 1.2))))
    return columns, 2.1 + max(0.0, widest * math.sin(slant) - 0.6)


def _per_condition(analysis: MetricAnalysis, shown: Sequence[ConditionSummary],
                   methods: Sequence[str], kind: str) -> tuple[Figure, list[Axes]]:
    """One panel per condition with the methods side by side."""
    several = len({group.category for group in shown}) > 1
    names = [shortened(name) for name in methods]
    figure, axes = _grid(len(shown), *_room(names, 2 if len(methods) > 4 else 3))
    for axis, group in zip(axes, shown, strict=True):
        for index, item in enumerate(group.methods):
            if item.summary is None:
                continue
            colour, marker = _look(index)
            values = _values(item)
            if kind == "bars":
                axis.bar(index, item.summary.mean, width=0.62, color=colour)
                axis.errorbar(index, item.summary.mean,
                              yerr=np.array(_bar_error(item.summary)).reshape(2, 1),
                              color=INK, linewidth=0.9, capsize=2.5)
            elif kind == "box":
                if values.size >= BOX_MINIMUM:
                    axis.boxplot(values, positions=[index], widths=0.5, whis=(0, 100),
                                 showfliers=False, manage_ticks=False,
                                 boxprops={"color": colour}, whiskerprops={"color": colour},
                                 capprops={"color": colour}, medianprops={"color": INK})
                offsets = np.linspace(-0.16, 0.16, values.size) if values.size > 1 else [0.0]
                axis.plot(index + np.asarray(offsets), values, marker, color=colour,
                          markersize=2.6, alpha=0.8, linestyle="none")
            else:
                axis.errorbar(index, item.summary.mean,
                              yerr=np.array(_bar_error(item.summary)).reshape(2, 1),
                              color=colour, marker=marker, markersize=4.5, linewidth=1.1,
                              capsize=2.5)
        if group.input is not None and kind != "bars":
            axis.axhline(group.input.mean, color=_INPUT_COLOUR, linewidth=0.8, linestyle="--")
        axis.set_xticks(range(len(methods)), names,
                        rotation=_SLANT, ha="right", rotation_mode="anchor")
        axis.set_xlim(-0.6, len(methods) - 0.4)
        axis.set_title(_title(group, several), loc="left", fontsize=8, color=INK)
        if kind == "bars" or analysis.metric.better == "zero":
            axis.axhline(0, color=MUTED, linewidth=0.6)
    figure.supylabel(_unit(analysis, shown), fontsize=8)
    if kind != "bars" and any(group.input for group in shown):
        axes[0].plot([], [], color=_INPUT_COLOUR, linewidth=0.8, linestyle="--",
                     label=INPUT_ROW)
        axes[0].legend(fontsize=6, frameon=False)
    return figure, axes


def _legend(figure: Figure, axes: Sequence[Axes]) -> None:
    entries: dict[str, object] = {}
    for axis in axes:
        for handle, label in zip(*axis.get_legend_handles_labels(), strict=True):
            entries.setdefault(label, handle)
    figure.legend(entries.values(), entries.keys(), loc="outside upper center", fontsize=7,
                  frameon=False, ncols=3)


def _lines(analysis: MetricAnalysis, shown: Sequence[ConditionSummary],
           methods: Sequence[str]) -> tuple[Figure, list[Axes]]:
    """One panel per series of conditions that differ only in their target SNR."""
    series: dict[tuple[str, str], list[ConditionSummary]] = {}
    for group in shown:
        if group.condition.series is not None:
            series.setdefault((group.condition.series, group.category), []).append(group)
    series = {key: sorted(items, key=lambda group: group.condition.target_snr_db or 0.0)
              for key, items in series.items() if len(items) > 1}
    if not series:
        raise InvalidParameterError(
            "A line over the SNR needs at least two conditions that differ only in their target "
            "SNR.")
    several = len({category for _, category in series}) > 1
    figure, axes = _grid(len(series), 2, 2.6)
    for axis, ((name, _), items) in zip(axes, series.items(), strict=True):
        for index, method in enumerate(methods):
            points = [(group.condition.target_snr_db, group.methods[index].summary)
                      for group in items]
            known = [(x, summary) for x, summary in points if summary is not None]
            if not known:
                continue
            colour, marker = _look(index)
            axis.errorbar([x for x, _ in known], [summary.mean for _, summary in known],
                          yerr=np.array([_bar_error(summary) for _, summary in known]).T,
                          color=colour, marker=marker, markersize=4, linewidth=1.2, capsize=2,
                          label=plain(method, 34))
        before = [(group.condition.target_snr_db, group.input.mean) for group in items
                  if group.input]
        if before:
            axis.plot([x for x, _ in before], [y for _, y in before], color=_INPUT_COLOUR,
                      linewidth=0.9, linestyle="--", label=INPUT_ROW)
        category = f" (category {EVIDENCE_CATEGORIES[items[0].category]['number']})"
        axis.set_title(plain(name, 50) + (category if several else ""), loc="left", fontsize=8,
                       color=INK)
        definition = items[0].condition.snr_definition
        axis.set_xlabel("Target SNR of the input (dB"
                        + (", QRS amplitude)" if definition == "qrs_amplitude" else ")"),
                        fontsize=8)
        axis.set_xticks(sorted({group.condition.target_snr_db for group in items}))
    figure.supylabel(_unit(analysis, shown), fontsize=8)
    _legend(figure, axes)
    return figure, axes


def _types(analysis: MetricAnalysis, shown: Sequence[ConditionSummary],
           methods: Sequence[str]) -> tuple[Figure, list[Axes]]:
    """Noise types side by side. One panel per level, because only equal levels compare."""
    levels: dict[tuple[float | None, str | None, str], list[ConditionSummary]] = {}
    for group in shown:
        condition = group.condition
        if condition.types:
            key = condition.target_snr_db, condition.snr_definition, group.category
            levels.setdefault(key, []).append(group)
    levels = {key: items for key, items in levels.items()
              if key[0] is not None and len({group.condition.types for group in items}) > 1}
    if not levels:
        raise InvalidParameterError(
            "A comparison of noise types needs conditions with different types at the same target "
            "SNR.")
    figure, axes = _grid(len(levels), 1, 2.7)
    several = len({category for _, _, category in levels}) > 1
    spread = min(0.7, 0.13 * max(len(methods) - 1, 0))
    for axis, ((level, definition, category), items) in zip(axes, levels.items(), strict=True):
        for index, method in enumerate(methods):
            shift = (index / (len(methods) - 1) - 0.5) * spread if len(methods) > 1 else 0.0
            known = [(position + shift, group.methods[index].summary)
                     for position, group in enumerate(items) if group.methods[index].summary]
            if not known:
                continue
            colour, marker = _look(index)
            axis.errorbar([x for x, _ in known], [summary.mean for _, summary in known],
                          yerr=np.array([_bar_error(summary) for _, summary in known]).T,
                          color=colour, marker=marker, markersize=4.5, linestyle="none",
                          elinewidth=1.1, capsize=2, label=plain(method, 34))
        axis.set_xticks(range(len(items)), [plain(group.noise_label, max(12, 90 // len(items)))
                                            for group in items])
        axis.set_xlim(-0.5, len(items) - 0.5)
        text = f"Input at {level:g} dB SNR"
        if definition == "qrs_amplitude":
            text += " (QRS amplitude)"
        if several:
            text += f", category {EVIDENCE_CATEGORIES[category]['number']}"
        axis.set_title(text, loc="left", fontsize=8, color=INK)
        if analysis.metric.better == "zero" or analysis.metric.id == "snr_improvement_db":
            axis.axhline(0, color=MUTED, linewidth=0.6)
    figure.supylabel(_unit(analysis, shown), fontsize=8)
    _legend(figure, axes)
    return figure, axes

