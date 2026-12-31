"""Wavelet shrinkage with PyWavelets."""

from __future__ import annotations

import math

import numpy as np
import pywt

from ..core import (
    ALGORITHMS,
    Algorithm,
    AlgorithmDoc,
    FloatArray,
    InvalidParameterError,
    ParameterSpec,
    ProcessingResult,
)

#: Median absolute deviation of a standard normal variable.
MAD_TO_SIGMA = 0.6744897501960817
#: Orthogonal and biorthogonal families that support the discrete transform.
FAMILIES = ("db", "sym", "coif", "bior")
WAVELETS = tuple(name for family in FAMILIES for name in pywt.wavelist(family))


def mad_sigma(coefficients: FloatArray) -> float:
    """Robust noise standard deviation, ``median(|d|) / 0.6745``."""
    return float(np.median(np.abs(coefficients)) / MAD_TO_SIGMA)


def universal_threshold(sigma: float, n: int) -> float:
    """VisuShrink threshold, sigma * sqrt(2 ln N)."""
    return sigma * math.sqrt(2.0 * math.log(max(n, 2)))


def minimax_threshold(sigma: float, n: int) -> float:
    """Minimax threshold approximation of Donoho and Johnstone (zero for N <= 32)."""
    return 0.0 if n <= 32 else sigma * (0.3936 + 0.1829 * math.log2(n))


def sure_threshold(coefficients: FloatArray, sigma: float) -> float:
    r"""Threshold minimising Stein's unbiased risk estimate for soft thresholding.

    For coefficients normalised by ``sigma``,

    .. math:: SURE(t) = N - 2\,\#\{|x_i| \le t\} + \sum_i \min(|x_i|, t)^2

    The minimum is attained at one of the :math:`|x_i|` or at zero, so the search is exact.
    """
    if sigma <= 0:
        return 0.0
    magnitude = np.sort(np.abs(coefficients) / sigma)
    n = magnitude.size
    squares = magnitude**2
    rank = np.arange(1, n + 1)
    risk = n - 2 * rank + np.cumsum(squares) + (n - rank) * squares
    best = int(np.argmin(risk))
    # The candidate t = 0 keeps everything and has risk n.
    return 0.0 if risk[best] >= n else float(magnitude[best] * sigma)


def bayes_threshold(coefficients: FloatArray, sigma: float) -> float:
    """BayesShrink threshold, sigma^2 / sigma_x with sigma_x^2 = max(var(d) - sigma^2, 0)."""
    signal_variance = float(np.mean(coefficients**2)) - sigma**2
    if signal_variance <= 0:
        return float(np.max(np.abs(coefficients)))  # the level is pure noise: remove it
    return sigma**2 / math.sqrt(signal_variance)


#: P, QRS and T waves have most of their power below this frequency.
_ECG_DOMINATED_HZ = 15.0


@ALGORITHMS.register
class WaveletDenoising(Algorithm):
    id = "wavelet"
    name = "Wavelet denoising"
    version = "1.0.1"
    category = "Wavelet"
    parameters = (
        ParameterSpec("wavelet", "Wavelet", "choice", "sym8",
                      "Discrete wavelet. Families: Daubechies (db), symlets (sym), coiflets "
                      "(coif) and biorthogonal (bior).", choices=WAVELETS),
        ParameterSpec("level", "Decomposition level", "int", 5,
                      "Number of levels L. The coarsest approximation covers 0 to fs/2^(L+1).",
                      "", minimum=1, maximum=16),
        ParameterSpec("threshold_rule", "Threshold rule", "choice", "universal",
                      "universal, minimax, sure and bayes estimate the threshold from the data. "
                      "manual uses the value given below.",
                      choices=("universal", "minimax", "sure", "bayes", "manual")),
        ParameterSpec("shrinkage", "Shrinkage", "choice", "soft",
                      "soft subtracts the threshold, hard keeps or removes, garrote is a "
                      "compromise between them.", choices=("soft", "hard", "garrote")),
        ParameterSpec("noise_estimate", "Noise estimate", "choice", "global",
                      "global uses the finest level for every level and assumes white noise. "
                      "per_level estimates each level separately, for coloured noise.",
                      choices=("global", "per_level"),
                      visible_when={"threshold_rule": ("universal", "minimax", "sure", "bayes")}),
        ParameterSpec("threshold_scale", "Threshold multiplier", "float", 1.0,
                      "Factor applied to the estimated threshold.", "", minimum=0.0,
                      maximum=10.0,
                      visible_when={"threshold_rule": ("universal", "minimax", "sure", "bayes")}),
        ParameterSpec("manual_threshold", "Manual threshold", "float", 0.1,
                      "Threshold in signal units.", "signal units", minimum=0.0,
                      visible_when={"threshold_rule": ("manual",)}),
        ParameterSpec("remove_approximation", "Remove approximation", "bool", False,
                      "Set the coarsest approximation to zero, which removes baseline wander "
                      "below about fs/2^(L+1) together with any ECG content there."),
    )
    doc = AlgorithmDoc(
        principle="An ECG is concentrated in few large wavelet coefficients whereas white noise "
                  "spreads evenly over all of them. Shrinking small detail coefficients towards "
                  "zero removes mostly noise.",
        formula=r"\hat{s} = W^{-1}\,\eta_\lambda(W x),\quad "
                r"\eta^{soft}_\lambda(d) = \operatorname{sgn}(d)\max(|d| - \lambda, 0),\quad "
                r"\lambda_{univ} = \hat\sigma\sqrt{2\ln N},\ "
                r"\hat\sigma = \frac{\operatorname{median}|d_1|}{0.6745}",
        inputs="Uniformly sampled signal long enough for the chosen level and wavelet.",
        assumptions=("Noise is additive and Gaussian. The global estimate also assumes white.",
                     "The finest level contains mostly noise."),
        limitations=(
            "The transform is not shift-invariant, so small ripples can appear near the QRS.",
            "Soft thresholding lowers the R peak; hard thresholding can leave isolated spikes.",
            "Per-level noise estimates assume that noise dominates every level. Below about 15 Hz "
            "the ECG itself dominates, so the threshold becomes too large and removes ECG.",
            "Baseline wander stays in the approximation and is not removed unless requested.",
            "At a low sampling frequency the finest level contains QRS energy, which inflates "
            "the noise estimate.",
            "The whole segment is transformed at once: this is not a real-time method.",
        ),
        implementation="PyWavelets wavedec, threshold and waverec with symmetric extension. "
                       "Threshold rules are implemented here.",
        references=(
            "Donoho DL, Johnstone IM. Ideal spatial adaptation by wavelet shrinkage. "
            "Biometrika 1994; 81(3):425-455.",
            "Donoho DL, Johnstone IM. Adapting to unknown smoothness via wavelet shrinkage. "
            "J Am Stat Assoc 1995; 90(432):1200-1224.",
            "Chang SG, Yu B, Vetterli M. Adaptive wavelet thresholding for image denoising and "
            "compression. IEEE Trans Image Process 2000; 9(9):1532-1546.",
        ),
    )

    def _apply(self, x, fs, params, reference):
        wavelet = pywt.Wavelet(params["wavelet"])
        level = params["level"]
        deepest = pywt.dwt_max_level(x.size, wavelet.dec_len)
        if level > deepest:
            raise InvalidParameterError(
                f"Level {level} is too deep for {x.size} samples with {params['wavelet']}; the "
                f"maximum is {deepest}. Deeper levels consist only of boundary effects."
            )
        coefficients = pywt.wavedec(x, wavelet, mode="symmetric", level=level)
        global_sigma = mad_sigma(coefficients[-1])
        rule, per_level = params["threshold_rule"], params["noise_estimate"] == "per_level"
        thresholds: list[float] = []
        kept: list[float] = []
        for index in range(1, len(coefficients)):
            detail = coefficients[index]
            if rule == "manual":
                threshold = params["manual_threshold"]
            else:
                sigma = mad_sigma(detail) if per_level else global_sigma
                if rule == "universal":
                    threshold = universal_threshold(sigma, x.size)
                elif rule == "minimax":
                    threshold = minimax_threshold(sigma, x.size)
                elif rule == "sure":
                    threshold = sure_threshold(detail, sigma)
                else:
                    threshold = bayes_threshold(detail, sigma)
                threshold *= params["threshold_scale"]
            if threshold > 0:
                # The garrote divides by the coefficient; exact zeros stay zero.
                with np.errstate(divide="ignore", invalid="ignore"):
                    shrunk = pywt.threshold(detail, threshold, mode=params["shrinkage"])
                # PyWavelets keeps a coefficient that equals the threshold in hard mode. SURE and
                # BayesShrink take the threshold from a coefficient, so this happens: a level that
                # BayesShrink wants to remove would keep its largest one.
                shrunk = np.where(np.abs(detail) <= threshold, 0.0, shrunk)
                coefficients[index] = np.where(detail == 0, 0.0, shrunk)
            thresholds.append(float(threshold))
            kept.append(float(np.count_nonzero(coefficients[index]) / detail.size))
        if params["remove_approximation"]:
            coefficients[0] = np.zeros_like(coefficients[0])
        warnings = []
        ecg_levels = [j for j in range(level, 0, -1) if fs / 2**j <= _ECG_DOMINATED_HZ]
        if per_level and rule != "manual" and ecg_levels:
            warnings.append(
                f"Per-level noise estimates at levels {ecg_levels[-1]} to {level} (below "
                f"{fs / 2 ** ecg_levels[-1]:.3g} Hz) mostly measure the ECG, so their thresholds "
                "remove ECG. Use the global estimate or fewer levels."
            )
        output = pywt.waverec(coefficients, wavelet, mode="symmetric")[: x.size]
        return ProcessingResult(
            output, "offline_block",
            diagnostics={
                "noise_sigma_estimate": global_sigma,
                # Listed from the coarsest detail level to the finest.
                "detail_levels": list(range(level, 0, -1)),
                "thresholds": thresholds,
                "fraction_kept": kept,
                "approximation_upper_hz": fs / 2 ** (level + 1),
            },
            warnings=warnings,
            delay_samples=0.0,
            transient_samples=min(x.size, wavelet.dec_len * 2**level),
        )
