r"""Where the remaining error of a method comes from.

The error of an output is :math:`e = L(s + \sum_i v_i) - s`, with the clean signal :math:`s`, the
noise components :math:`v_i` and the method :math:`L`. If :math:`L` is linear, this splits exactly:

.. math:: e = \underbrace{L s - s}_{\text{distortion}} + \sum_i \underbrace{L v_i}_{\text{residue}}

The distortion is what the method does to a noise-free ECG. The residue of a component shows how
well the method handles that type of noise. The parts add up as waveforms. Their powers add up
only approximately, because the parts can be correlated.

For a nonlinear or adaptive method no such split exists: what it does to one component depends on
the others. The residues are then left out instead of estimated. Test each noise type on its own to
learn how such a method handles it. The level of each component in the input is always given.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import numpy as np

from ..core import ALGORITHMS, FloatArray
from ..evaluation import EvaluationConfig, evaluation_window
from ..evaluation.metrics import apply_dc

if TYPE_CHECKING:
    from .config import MethodConfig
    from .runner import ChainResult, Condition

#: Largest accepted gap between the sum of the parts and the error, relative to the signal.
_TOLERANCE = 1e-6


def attribute_error(
    condition: Condition, method: MethodConfig, chain: ChainResult, evaluation: EvaluationConfig
) -> dict[str, Any] | None:
    """Split the error of ``chain`` by origin. ``None`` without known added noise.

    All values are RMS amplitudes in the evaluation window, under its offset convention.
    Components of the same type are taken together. ``available`` says whether the split exists.
    """
    from .runner import run_chain

    if condition.noise is None:
        return None
    window = slice(*evaluation_window(condition.signal.size, condition.fs,
                                      evaluation.edge_exclusion_s))

    def output(x: FloatArray) -> FloatArray:
        return run_chain(replace(condition, signal=x), method).output

    def rms(x: FloatArray) -> float:
        return float(np.sqrt(np.mean(apply_dc(x[window], evaluation.dc_mode) ** 2)))

    grouped: dict[str, tuple[str, FloatArray]] = {}
    for detail, part in zip(condition.noise.details, condition.noise.components, strict=True):
        name, earlier = grouped.get(detail["type"], (detail["name"], np.zeros(part.size)))
        grouped[detail["type"]] = name, earlier + part

    levels = {kind: rms(part) for kind, (_, part) in grouped.items()}

    def refused(reason: str) -> dict[str, Any]:
        return {"available": False, "reason": reason, "distortion_rms": None, "sources": [
            {"type": kind, "name": name, "input_rms": levels[kind], "output_rms": None,
             "reduction_db": None} for kind, (name, _) in grouped.items()]}

    nonlinear = [ALGORITHMS.get(step.algorithm).name for step in method.steps
                 if not ALGORITHMS.get(step.algorithm).linear]
    if nonlinear:
        return refused(
            f"{nonlinear[0]} is not linear, so its error cannot be split into distortion and "
            "single noise types. Test each noise type on its own instead."
        )

    distortion = output(condition.original) - condition.original
    total = distortion.copy()
    sources = []
    for kind, (name, part) in grouped.items():
        residue = output(part)
        total += residue
        before, after = levels[kind], rms(residue)
        sources.append({
            "type": kind, "name": name, "input_rms": before, "output_rms": after,
            "reduction_db": 20 * math.log10(before / after) if before > 0 and after > 0 else None,
        })
    gap = float(np.max(np.abs(total - (chain.output - condition.original))))
    if gap > _TOLERANCE * float(np.max(np.abs(condition.signal))):
        return refused("The parts do not add up to the error. A step of this method declares "
                       "itself linear but is not.")
    return {"available": True, "reason": None, "distortion_rms": rms(distortion),
            "sources": sources}
