r"""Adaptive FIR filters: LMS, normalised LMS and RLS.

All three share one structure. A primary input :math:`d[n]` (the noisy ECG) and a reference
:math:`u[n]` are given. A transversal filter forms an estimate from the last ``L`` reference
samples :math:`\mathbf u_n = (u[n], \dots, u[n-L+1])^T`:

.. math:: y[n] = \mathbf w_n^T \mathbf u_n, \qquad e[n] = d[n] - y[n]

If the reference is correlated with the interference but not with the ECG, ``y`` converges to
the interference and the error ``e`` is the cleaned ECG.
"""

from __future__ import annotations

import math

import numpy as np
from scipy.linalg import eigvalsh, toeplitz

from ..core import (
    ALGORITHMS,
    Algorithm,
    AlgorithmDoc,
    FloatArray,
    InvalidParameterError,
    NumericalInstabilityError,
    ParameterSpec,
    ProcessingResult,
)

LENGTH = ParameterSpec(
    "length", "Filter length", "int", 16,
    "Number of weights L. A sinusoidal reference needs only 2; more weights track a more "
    "complex path but converge more slowly and add gradient noise.", "taps", minimum=1,
    maximum=512,
)
OUTPUT = ParameterSpec(
    "output", "Output signal", "choice", "error",
    "error returns d - y: interference correlated with the reference is cancelled. estimate "
    "returns y: the part of the input that is predictable from the reference.",
    choices=("error", "estimate"),
)
_COMMON_ASSUMPTIONS = (
    "The reference is correlated with the interference and uncorrelated with the ECG. Any ECG "
    "in the reference is cancelled too.",
    "The path from reference to interference is well modelled by L weights and changes slowly.",
)
_REFERENCES = (
    "Widrow B, et al. Adaptive noise cancelling: principles and applications. Proc IEEE 1975; "
    "63(12):1692-1716.",
    "Haykin S. Adaptive Filter Theory.",
)
#: Weights beyond this magnitude relative to the signal indicate divergence.
_DIVERGENCE_FACTOR = 1e6
#: An estimate this many times larger than the input cannot be the interference in it.
_EXCESS_FACTOR = 10.0


class AdaptiveFilter(Algorithm):
    """Common input handling and diagnostics."""

    category = "Adaptive"
    requires_reference = True

    def adapt(
        self, d: FloatArray, u: FloatArray, params: dict
    ) -> tuple[FloatArray, FloatArray, FloatArray]:
        """Return ``(estimate, weight norm, final weights)``."""
        raise NotImplementedError

    def precheck(self, u: FloatArray, params: dict) -> list[str]:
        return []

    def _apply(self, x, fs, params, reference):
        assert reference is not None
        if float(np.max(np.abs(reference))) == 0.0:
            raise InvalidParameterError("The reference is zero everywhere; nothing can adapt.")
        warnings = self.precheck(reference, params)
        with np.errstate(over="ignore", invalid="ignore"):
            estimate, weight_norm, weights = self.adapt(x, reference, params)
        largest = max(float(np.max(np.abs(x))), 1e-300)
        limit = _DIVERGENCE_FACTOR * largest
        if not np.isfinite(estimate).all() or float(np.max(np.abs(estimate))) > limit:
            raise NumericalInstabilityError(
                f"{self.name} diverged. Reduce the step size (LMS, NLMS) or move the forgetting "
                "factor towards 1 and shorten the filter (RLS)."
            )
        excess = float(np.max(np.abs(estimate))) / largest
        if excess > _EXCESS_FACTOR:
            warnings.append(
                f"The estimated interference reached {excess:.3g} times the largest value of the "
                "input, so the filter was temporarily unstable. Do not trust the output there. "
                "Reduce the step size (LMS, NLMS), or shorten the filter or move the forgetting "
                "factor towards 1 (RLS)."
            )
        error = x - estimate
        convergence = convergence_index(weight_norm, max(1, round(0.25 * fs)))
        return ProcessingResult(
            error if params["output"] == "error" else estimate,
            "causal",
            diagnostics={
                "convergence_time_s": convergence / fs,
                "final_weights": [float(value) for value in weights],
            },
            warnings=warnings,
            traces={"interference_estimate": estimate, "error": error,
                    "weight_norm": weight_norm},
            delay_samples=0.0 if params["output"] == "error" else None,
            transient_samples=min(convergence, x.size),
        )


def convergence_index(weight_norm: FloatArray, block: int) -> int:
    """First sample after which the weights are near their steady-state level (heuristic).

    The weights of a converged filter keep fluctuating, so single values say little. The norm is
    therefore reduced to medians over blocks. The last quarter of the blocks defines the level
    and its robust spread; a block belongs to the steady state if it lies within three spreads
    or 10 % of that level, whichever is wider. The result is the first steady block after which
    at least 90 % of the blocks are steady. If the weights still drift at the end of the
    segment, it lies late in the segment.
    """
    count = weight_norm.size // block
    if count < 4:
        return weight_norm.size
    medians = np.median(weight_norm[: count * block].reshape(count, block), axis=1)
    tail = medians[-(count // 4):]
    level = float(np.median(tail))
    spread = 1.4826 * float(np.median(np.abs(tail - level)))
    inside = np.abs(medians - level) <= max(3 * spread, 0.1 * level)
    # Share of steady blocks from each block to the end. Rare excursions are tolerated.
    share = np.cumsum(inside[::-1])[::-1] / np.arange(count, 0, -1)
    steady = np.flatnonzero(inside & (share >= 0.9))
    return int(steady[0]) * block if steady.size else weight_norm.size


def _padded(u: FloatArray, length: int) -> FloatArray:
    """Reference preceded by ``length - 1`` zeros: ``padded[n:n+L]`` is the reversed window."""
    return np.concatenate((np.zeros(length - 1), u))


@ALGORITHMS.register
class LMSFilter(AdaptiveFilter):
    id = "lms"
    name = "LMS adaptive filter"
    parameters = (
        LENGTH,
        ParameterSpec("step_size", "Step size", "float", 0.01,
                      "Learning rate mu in 1/(signal units)^2. It must be small compared with "
                      "2/(L times the reference power).", "", minimum=0.0,
                      exclusive_minimum=True),
        ParameterSpec("leakage", "Leakage", "float", 0.0,
                      "Fraction by which the weights decay per sample. Zero gives standard LMS.",
                      "", minimum=0.0, maximum=0.1),
        OUTPUT,
    )
    doc = AlgorithmDoc(
        principle="Stochastic gradient descent on the instantaneous squared error.",
        formula=r"\mathbf w_{n+1} = (1-\gamma)\,\mathbf w_n + \mu\, e[n]\,\mathbf u_n",
        inputs="Primary signal and a reference of equal length.",
        assumptions=_COMMON_ASSUMPTIONS,
        limitations=(
            "Stable in the mean only for 0 < mu < 2/lambda_max, where lambda_max is the largest "
            "eigenvalue of the reference autocorrelation matrix.",
            "The usable step size depends on the signal units and reference power.",
            "The QRS complex acts as a large disturbance and perturbs the weights.",
            "Some texts write the update with 2 mu. This implementation does not.",
        ),
        implementation="Direct recursion in NumPy.",
        references=_REFERENCES,
        properties=(
            ("Initialisation", "All weights start at zero, and the reference is taken as zero "
             "before the segment. The output therefore equals the input at first."),
            ("Convergence", "The mean weight error along eigenvector i of the reference "
             "correlation matrix decays with a time constant of about 1/(mu lambda_i) samples. The "
             "smallest eigenvalue sets the pace, so a coloured reference converges slowly."),
            ("Steady state", "The remaining excess error is about mu L P / 2 of the power of the "
             "undisturbed output, where P is the reference power. The undisturbed output contains "
             "the ECG, so a strong ECG causes a large excess error."),
            ("Stability", "In the mean for 0 < mu < 2/lambda_max. Larger steps are refused. Above "
             "2/(3 L P) a warning is given, because the mean-square error may grow first."),
            ("Cost", "About 2 L multiplications per sample."),
        ),
    )

    def precheck(self, u, params):
        length, mu = params["length"], params["step_size"]
        power = float(np.mean(u**2))
        lags = np.array([np.dot(u[: u.size - k], u[k:]) for k in range(min(length, u.size))])
        largest = float(eigvalsh(toeplitz(lags / u.size))[-1])
        if mu >= 2.0 / largest:
            raise InvalidParameterError(
                f"Step size {mu:g} is not below the stability limit 2/lambda_max = "
                f"{2.0 / largest:.4g} for this reference; the filter would diverge."
            )
        conservative = 2.0 / (3.0 * length * power)
        if mu > conservative:
            return [
                f"Step size {mu:g} exceeds the conservative mean-square bound "
                f"2/(3 L P) = {conservative:.4g}. Expect large weight fluctuation."
            ]
        return []

    def adapt(self, d, u, params):
        length, mu, keep = params["length"], params["step_size"], 1.0 - params["leakage"]
        padded = _padded(u, length)
        w = np.zeros(length)
        estimate, norm = np.empty(d.size), np.empty(d.size)
        for n in range(d.size):
            window = padded[n : n + length]
            y = float(w @ window)
            estimate[n] = y
            w = keep * w + (mu * (d[n] - y)) * window
            norm[n] = math.sqrt(float(w @ w))
        return estimate, norm, w[::-1]


@ALGORITHMS.register
class NLMSFilter(AdaptiveFilter):
    id = "nlms"
    name = "Normalised LMS adaptive filter"
    parameters = (
        LENGTH,
        ParameterSpec("step_size", "Normalised step size", "float", 0.05,
                      "Dimensionless learning rate, stable between 0 and 2.", "", minimum=0.0,
                      exclusive_minimum=True, maximum=2.0, exclusive_maximum=True),
        ParameterSpec("regularisation", "Regularisation", "float", 1e-6,
                      "Added to the window energy so the update stays bounded when the "
                      "reference is almost zero.", "signal²", minimum=0.0,
                      exclusive_minimum=True),
        OUTPUT,
    )
    doc = AlgorithmDoc(
        principle="LMS with a step size divided by the current energy of the reference window, "
                  "which makes convergence independent of the reference level.",
        formula=r"\mathbf w_{n+1} = \mathbf w_n + "
                r"\frac{\mu}{\varepsilon + \lVert\mathbf u_n\rVert^2}\, e[n]\,\mathbf u_n",
        inputs="Primary signal and a reference of equal length.",
        assumptions=_COMMON_ASSUMPTIONS,
        limitations=("Stable for 0 < mu < 2, but the steady-state error grows with mu.",
                     "Large updates occur when the reference is weak while the ECG is strong."),
        implementation="Direct recursion in NumPy.",
        references=_REFERENCES,
        properties=(
            ("Initialisation", "All weights start at zero, and the reference is taken as zero "
             "before the segment. The output therefore equals the input at first."),
            ("Convergence", "For a white reference the mean weight error decays with a time "
             "constant of about L/mu samples, whatever the level of the reference."),
            ("Steady state", "For a white reference and a long filter the excess error is about "
             "mu/(2 - mu) of the power of the undisturbed output, which contains the ECG."),
            ("Stability", "In the mean square for 0 < mu < 2. Other values are refused."),
            ("Cost", "About 3 L multiplications and one division per sample."),
        ),
    )

    def adapt(self, d, u, params):
        length, mu, eps = params["length"], params["step_size"], params["regularisation"]
        padded = _padded(u, length)
        w = np.zeros(length)
        estimate, norm = np.empty(d.size), np.empty(d.size)
        for n in range(d.size):
            window = padded[n : n + length]
            y = float(w @ window)
            estimate[n] = y
            w = w + (mu * (d[n] - y) / (eps + float(window @ window))) * window
            norm[n] = math.sqrt(float(w @ w))
        return estimate, norm, w[::-1]


@ALGORITHMS.register
class RLSFilter(AdaptiveFilter):
    id = "rls"
    name = "RLS adaptive filter"
    parameters = (
        ParameterSpec("length", "Filter length", "int", 8,
                      "Number of weights L. Cost per sample grows with L squared.", "taps",
                      minimum=1, maximum=128),
        ParameterSpec("forgetting", "Forgetting factor", "float", 0.9995,
                      "Weight lambda of past samples. The memory is about 1/(1 - lambda) "
                      "samples; 1 means infinite memory.", "", minimum=0.9, maximum=1.0),
        ParameterSpec("regularisation", "Regularisation", "float", 0.01,
                      "Initial diagonal loading delta: P(0) = I/delta.", "signal²",
                      minimum=0.0, exclusive_minimum=True),
        OUTPUT,
    )
    doc = AlgorithmDoc(
        principle="Recursive solution of the exponentially weighted least-squares problem. It "
                  "converges faster than LMS and does not depend on the reference spectrum.",
        formula=r"\mathbf k_n = \frac{\mathbf P_{n-1}\mathbf u_n}"
                r"{\lambda + \mathbf u_n^T\mathbf P_{n-1}\mathbf u_n},\quad "
                r"\mathbf w_n = \mathbf w_{n-1} + \mathbf k_n e[n],\quad "
                r"\mathbf P_n = \lambda^{-1}(\mathbf P_{n-1} - "
                r"\mathbf k_n\mathbf u_n^T\mathbf P_{n-1})",
        inputs="Primary signal and a reference of equal length.",
        assumptions=_COMMON_ASSUMPTIONS,
        limitations=(
            "If the reference does not excite all L directions, as a sinusoid does not for "
            "L > 2, P grows by 1/lambda per sample in the others (covariance wind-up). This is "
            "detected and reported as an error.",
            "The output is the a priori error, which uses past weights only.",
        ),
        implementation="Conventional covariance recursion in NumPy; P is symmetrised each step.",
        references=_REFERENCES,
        properties=(
            ("Initialisation", "Weights start at zero and P at I/delta. The result is exactly the "
             "least-squares solution with an additional penalty delta lambda^n |w|^2, which fades "
             "with time."),
            ("Convergence", "Within a few times L samples if the reference excites every weight, "
             "and independent of its spectrum."),
            ("Steady state", "The excess error is about L (1 - lambda)/(1 + lambda) of the power "
             "of the undisturbed output. With lambda = 1 it vanishes, but changes are no longer "
             "followed."),
            ("Stability", "The recursion is stable in exact arithmetic. With lambda < 1 and a "
             "reference that does not excite every weight, P grows without bound. This is detected "
             "and reported as an error."),
            ("Cost", "Proportional to L squared per sample."),
        ),
    )

    def adapt(self, d, u, params):
        length, lam = params["length"], params["forgetting"]
        padded = _padded(u, length)
        w = np.zeros(length)
        p = np.eye(length) / params["regularisation"]
        ceiling = 1e10 * p[0, 0]
        estimate, norm = np.empty(d.size), np.empty(d.size)
        for n in range(d.size):
            window = padded[n : n + length]
            pu = p @ window
            y = float(w @ window)
            estimate[n] = y
            gain = pu / (lam + float(window @ pu))
            w = w + gain * (d[n] - y)
            p = (p - np.outer(gain, pu)) / lam
            p = 0.5 * (p + p.T)
            norm[n] = math.sqrt(float(w @ w))
            if n % 256 == 0 and not float(np.max(np.diagonal(p))) < ceiling:
                raise NumericalInstabilityError(
                    "RLS covariance wind-up: the reference does not excite every weight. Use a "
                    "shorter filter (2 taps for a sinusoid) or a forgetting factor closer to 1."
                )
        return estimate, norm, w[::-1]
