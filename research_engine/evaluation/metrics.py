r"""Definitions of all evaluation metrics.

Notation: :math:`s` is the clean reference, :math:`\hat s` the signal under test, both after
the DC convention has been applied, and :math:`e = s - \hat s`.

**DC convention.** Most ECG filters remove the constant electrode offset. If a recording has
one, a comparison on raw values mainly measures that offset. ``remove_mean`` (default) subtracts
each signal's own mean over the evaluation window; ``raw`` compares values as they are.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np
from scipy import signal as sps

from ..core import FloatArray, InvalidSignalError, is_rounding_error

DcMode = Literal["remove_mean", "raw"]
Requirement = Literal["reference", "beats", "reference+beats", "nothing"]


@dataclass(frozen=True)
class MetricSpec:
    """Published definition of one metric."""

    id: str
    name: str
    unit: str
    better: Literal["higher", "lower", "zero"]
    requires: Requirement
    formula: str
    meaning: str
    caution: str
    #: Whether zero means "none of it", so that the length of a bar is meaningful. The zero of an
    #: SNR in dB only says that signal and noise are equally strong.
    meaningful_zero: bool = True

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


METRICS: dict[str, MetricSpec] = {spec.id: spec for spec in (
    MetricSpec("snr_db", "SNR", "dB", "higher", "reference",
               r"10\log_{10}\frac{\sum s^2}{\sum e^2}",
               "Power of the reference relative to the total error.",
               "The error includes waveform distortion as well as residual noise. SNR does not "
               "say which part of the beat was damaged.", meaningful_zero=False),
    MetricSpec("snr_improvement_db", "SNR improvement", "dB", "higher", "reference",
               r"\mathrm{SNR}_{out} - \mathrm{SNR}_{in}",
               "SNR of the output minus SNR of the unprocessed input.",
               "Negative values mean that the method added more distortion than it removed noise. "
               "The improvement depends on the input: a method that helps at 0 dB can harm at "
               "20 dB."),
    MetricSpec("rmse", "RMSE", "signal", "lower", "reference",
               r"\sqrt{\tfrac1N\sum e^2}",
               "Typical error magnitude in signal units.",
               "Dominated by large errors, usually at the QRS complex."),
    MetricSpec("mae", "MAE", "signal", "lower", "reference",
               r"\tfrac1N\sum |e|",
               "Average absolute error in signal units.",
               "Weights long low-amplitude intervals heavily, so QRS damage is diluted."),
    MetricSpec("pearson_r", "Pearson correlation", "", "higher", "reference",
               r"\frac{\sum (s-\bar s)(\hat s-\bar{\hat s})}"
               r"{\sqrt{\sum (s-\bar s)^2\sum(\hat s-\bar{\hat s})^2}}",
               "Linear association between reference and output.",
               "Blind to gain and offset: an output scaled to half its size still scores 1. "
               "Correlation alone does not establish waveform fidelity."),
    MetricSpec("prd_percent", "PRD", "%", "lower", "reference",
               r"100\sqrt{\frac{\sum e^2}{\sum s_{raw}^2}}",
               "Error relative to the energy of the reference as stored.",
               "An offset in the reference inflates the denominator and flatters the result. "
               "Compare PRDN across recordings instead."),
    MetricSpec("prdn_percent", "PRDN", "%", "lower", "reference",
               r"100\sqrt{\frac{\sum e^2}{\sum (s-\bar s)^2}}",
               "PRD normalised by the variance of the reference.",
               "With the remove-mean convention PRDN equals 100 x 10^(-SNR/20). It restates SNR "
               "and is not independent evidence."),
    MetricSpec("lag_ms", "Estimated lag", "ms", "zero", "reference",
               r"\arg\max_k \sum_n s[n]\,\hat s[n+k]",
               "Delay of the output relative to the reference (positive means late), found "
               "within 500 ms of the delay that the method is known to have, if any, at a "
               "resolution of one sample.",
               "A single number cannot describe a delay that varies with frequency."),
    MetricSpec("rmse_aligned", "RMSE after alignment", "signal", "lower", "reference",
               r"\sqrt{\tfrac{1}{N'}\sum (s[n] - \hat s[n+k^*])^2}",
               "RMSE after removing the estimated lag, which separates delay from distortion.",
               "Equals RMSE when the lag is zero. Useful mainly for causal filters."),
    MetricSpec("edge_rmse", "RMSE at the ends", "signal", "lower", "reference",
               r"\sqrt{\operatorname{mean}_{n \notin \text{window}} e^2}",
               "RMSE in the parts at both ends that all other metrics exclude. Compared with the "
               "RMSE it shows boundary and start-up artifacts.",
               "Contains residual noise as well, and refers to a short time."),
    MetricSpec("log_spectral_distance_db", "Log-spectral distance", "dB", "lower", "reference",
               r"\sqrt{\operatorname{mean}_{0.5\text{–}40\,\mathrm{Hz}}"
               r"\bigl(10\log_{10} P_s/P_{\hat s}\bigr)^2}",
               "RMS difference of the Welch spectra in dB between 0.5 and 40 Hz.",
               "Ignores phase. Emphasises bands where the reference has little power."),
    MetricSpec("coherence", "Mean coherence", "", "higher", "reference",
               r"\operatorname{mean}_{0.5\text{–}40\,\mathrm{Hz}}"
               r"\frac{|P_{s\hat s}|^2}{P_s P_{\hat s}}",
               "Fraction of output power linearly explained by the reference, 0.5 to 40 Hz.",
               "Unaffected by linear time-invariant filtering, including filtering that "
               "distorts the ECG."),
    MetricSpec("qrs_rmse", "QRS-region RMSE", "signal", "lower", "reference+beats",
               r"\sqrt{\operatorname{mean}_{|n-r_k| \le 50\,ms} e^2}",
               "RMSE within 50 ms of the reference beats.",
               "Wide abnormal beats extend beyond this window."),
    MetricSpec("non_qrs_rmse", "RMSE outside QRS", "signal", "lower", "reference+beats",
               r"\sqrt{\operatorname{mean}_{|n-r_k| > 50\,ms} e^2}",
               "RMSE outside the QRS windows, covering P wave, ST segment and T wave.",
               "Does not separate the individual waves."),
    MetricSpec("noisy_part_rmse", "RMSE while noise is present", "signal", "lower", "reference",
               r"\sqrt{\operatorname{mean}_{n \in A} e^2},\quad "
               r"A = \{n : \text{noise was added}\}",
               "RMSE in the time to which noise was added. With noise that comes and goes, it "
               "shows how much a method removes when it is needed.",
               "Exists only if the added noise fills a part of the evaluation window. The offset "
               "is that of the whole window."),
    MetricSpec("quiet_part_rmse", "RMSE while no noise is present", "signal", "lower", "reference",
               r"\sqrt{\operatorname{mean}_{n \notin A} e^2}",
               "RMSE in the time without added noise. Everything here was caused by the method, "
               "so it shows the price of processing a signal that did not need it.",
               "A real recording contains noise of its own, and removing that counts as error "
               "here. Exists only if the added noise leaves a part of the window free."),
    MetricSpec("qrs_amplitude_error_percent", "QRS amplitude change", "%", "zero",
               "reference+beats",
               r"100\,\operatorname{median}_k\!\left(\frac{A_{pp}(\hat s,k)}{A_{pp}(s,k)}-1"
               r"\right)",
               "Median change of the QRS peak-to-peak amplitude. Negative means flattened.",
               "Residual noise raises peak-to-peak values, so noise can mask attenuation. Measured "
               "at the reference beats, so it is meaningless for an output delayed by 50 ms or "
               "more. The R amplitude change has neither problem."),
    MetricSpec("r_shift_ms", "R peak shift", "ms", "zero", "reference+beats",
               r"t_R(\hat s) - t_R(s)",
               "Shift of the R peak in the average beat, delay included. Positive means late.",
               "Measured on the average of all normal beats, so changes of single beats do not "
               "show."),
    MetricSpec("r_amplitude_change_percent", "R amplitude change", "%", "zero",
               "reference+beats",
               r"100\left(\frac{A_R(\hat s)}{A_R(s)}-1\right)",
               "Change of the R peak height above the isoelectric level, in the average beat. "
               "Negative means flattened.",
               "A constant delay does not count. Single beats may change more than the average."),
    MetricSpec("qrs_width_change_ms", "QRS width change", "ms", "zero", "reference+beats",
               r"w_{1/2}(\hat s) - w_{1/2}(s)",
               "Change of the width of the R wave at half its height, in the average beat. "
               "Positive means smeared.",
               "This is not the clinical QRS duration from onset to offset."),
    MetricSpec("p_amplitude_change_percent", "P amplitude change", "%", "zero",
               "reference+beats",
               r"100\left(\frac{A_P(\hat s)}{A_P(s)}-1\right)",
               "Change of the P wave height above the isoelectric level, in the average beat.",
               "The P wave is small. With few beats or strong noise the value is uncertain."),
    MetricSpec("p_shift_ms", "P-R interval change", "ms", "zero", "reference+beats",
               r"\Delta(t_P - t_R)",
               "Change of the time from the P peak to the R peak, in the average beat. Negative "
               "means that the P wave moved away from the R peak.",
               "A constant delay does not count. The broad peak makes the value less precise than "
               "one sample."),
    MetricSpec("t_amplitude_change_percent", "T amplitude change", "%", "zero",
               "reference+beats",
               r"100\left(\frac{A_T(\hat s)}{A_T(s)}-1\right)",
               "Change of the T wave height above the isoelectric level, in the average beat.",
               "Counts the largest deflection only, not the shape of the wave."),
    MetricSpec("t_shift_ms", "R-T interval change", "ms", "zero", "reference+beats",
               r"\Delta(t_T - t_R)",
               "Change of the time from the R peak to the T peak, in the average beat. Positive "
               "means that the T wave came later.",
               "A constant delay does not count. This is not the QT interval, which ends at the "
               "end of the T wave."),
    MetricSpec("st_level_change", "ST level change", "signal", "zero", "reference+beats",
               r"\Delta\,\operatorname{median}_{80\text{–}100\,\mathrm{ms}}",
               "Change of the level 80 to 100 ms after the R peak against the isoelectric level, "
               "in the average beat. High-pass filters can cause it.",
               "The interval is fixed, so with wide QRS complexes it does not lie in the ST "
               "segment. Not a clinical measurement."),
    MetricSpec("qrs_sensitivity", "QRS sensitivity", "", "higher", "beats",
               r"\frac{TP}{TP+FN}", "Fraction of reference beats that were detected.",
               "Depends on the detector as well as on the signal."),
    MetricSpec("qrs_ppv", "QRS positive predictive value", "", "higher", "beats",
               r"\frac{TP}{TP+FP}", "Fraction of detections that are reference beats.",
               "Depends on the detector as well as on the signal."),
    MetricSpec("qrs_f1", "QRS F1", "", "higher", "beats",
               r"\frac{2TP}{2TP+FP+FN}", "Harmonic mean of sensitivity and PPV.",
               "Saturates at 1 on easy signals and then cannot rank methods. Detection can be "
               "perfect while the waveform is badly distorted."),
    MetricSpec("qrs_timing_mae_ms", "QRS timing error", "ms", "lower", "beats",
               r"\tfrac{1}{TP}\sum |t_{det}-t_{ref}|",
               "Mean absolute timing error of matched beats.",
               "Includes the detector's own bias and any filter delay."),
    MetricSpec("qrs_timing_bias_ms", "QRS timing bias", "ms", "zero", "beats",
               r"\tfrac{1}{TP}\sum (t_{det}-t_{ref})",
               "Mean signed timing error. Positive means late.",
               "Reflects detector bias as well as filter delay."),
)}


#: Computing effort. Kept apart from :data:`METRICS`, because it describes the program and not the
#: signal, and because a repetition gives other values.
TIMING: dict[str, MetricSpec] = {spec.id: spec for spec in (
    MetricSpec("processing_time_ms", "Processing time", "ms", "lower", "nothing",
               r"t_{alg}",
               "Time that the steps of the method took. Only the computation inside the "
               "algorithms counts: reading data, making noise, building reference inputs, metrics "
               "and display are left out. Each method runs once before it is timed.",
               "Depends on the computer and on what else it does, and grows with the length of "
               "the segment. Compare values of one experiment only."),
    MetricSpec("processing_time_per_minute_ms", "Processing time per minute of signal", "ms/min",
               "lower", "nothing", r"t_{alg} / T_{signal}",
               "Processing time divided by the length of the segment, which makes segments of "
               "different length comparable.",
               "Assumes an effort proportional to the length. For short segments the fixed costs "
               "dominate. Not a statement about suitability for real-time use."),
)}


def error_part_metrics(noise_types: dict[str, str]) -> dict[str, MetricSpec]:
    """Definitions of the parts of the error, for noise types given as id and name.

    They exist for linear methods only, see :mod:`research_engine.experiments.attribution`.
    """
    specs = [MetricSpec(
        "distortion_rms", "Distortion of the ECG", "signal", "lower", "reference",
        r"\operatorname{RMS}(L s - s)",
        "What the method does to the signal before noise was added.",
        "Exists for linear methods only. A constant delay counts as distortion.")]
    specs += [MetricSpec(
        f"residue_rms_{kind}", f"Remaining noise: {name}", "signal", "lower", "reference",
        r"\operatorname{RMS}(L v_i)",
        f"What the method leaves of the component '{name}'.",
        "Exists for linear methods only. The RMS values of the parts do not add up to the RMSE, "
        "because the parts can be correlated.") for kind, name in noise_types.items()]
    return {spec.id: spec for spec in specs}


def apply_dc(x: FloatArray, mode: DcMode) -> FloatArray:
    return x - x.mean() if mode == "remove_mean" else x


def estimate_lag(
    reference: FloatArray, test: FloatArray, max_lag: int, expected: int = 0
) -> int:
    """Lag in samples that maximises the cross-correlation of mean-removed signals.

    The search covers ``max_lag`` on either side of ``expected``. An ECG is nearly periodic, so a
    delay close to one RR interval would otherwise be mistaken for no delay at all.
    """
    a, b = reference - reference.mean(), test - test.mean()
    if not np.any(a) or not np.any(b):
        return 0
    correlation = sps.correlate(b, a, mode="full", method="fft")
    lags = sps.correlation_lags(b.size, a.size, mode="full")
    inside = np.abs(lags - expected) <= max_lag
    if not inside.any():
        return 0
    # Rounding inside the FFT could prefer a neighbour of an exact tie; favour the smallest lag.
    values, candidates = correlation[inside], lags[inside]
    best = candidates[values >= values.max() * (1 - 1e-12)] if values.max() > 0 else candidates[:0]
    return int(best[np.argmin(np.abs(best - expected))]) if best.size else 0


def error_signal(reference: FloatArray, test: FloatArray, dc_mode: DcMode) -> FloatArray:
    """``s - y`` under the DC convention, exactly zero where only rounding remains."""
    error = apply_dc(reference, dc_mode) - apply_dc(test, dc_mode)
    return np.zeros_like(error) if is_rounding_error(error, reference, test) else error


def waveform_metrics(
    reference: FloatArray, test: FloatArray, fs: float, dc_mode: DcMode = "remove_mean",
    expected_lag: int = 0,
) -> dict[str, float | None]:
    """Sample-by-sample comparison with a true reference.

    A value is ``None`` where the metric is mathematically undefined, for example the SNR of an
    error-free output (infinite) or the correlation of a constant. ``expected_lag`` is the constant
    delay in samples that the method is known to have.
    """
    if reference.shape != test.shape:
        raise InvalidSignalError("Reference and test signals differ in length.")
    s = apply_dc(reference, dc_mode)
    variation = float(np.sum((reference - reference.mean()) ** 2))
    if variation == 0:
        raise InvalidSignalError("The reference is constant, so fidelity is undefined.")
    error = error_signal(reference, test, dc_mode)
    energy_error = float(np.sum(error**2))
    energy_signal = float(np.sum(s**2))
    energy_raw = float(np.sum(reference**2))
    centred = test - test.mean()
    spread = math.sqrt(variation * float(np.sum(centred**2)))
    correlation = (
        float(np.sum((reference - reference.mean()) * centred)) / spread if spread > 0 else None
    )
    # Alignment needs an overlap of at least a quarter of the window.
    known = expected_lag if abs(expected_lag) <= reference.size // 2 else 0
    lag = estimate_lag(reference, test, min(round(0.5 * fs), reference.size // 4), known)
    if lag >= 0:
        a, b = reference[: reference.size - lag], test[lag:]
    else:
        a, b = reference[-lag:], test[:lag]
    aligned = error_signal(a, b, dc_mode)
    return {
        "snr_db": 10 * math.log10(energy_signal / energy_error) if energy_error > 0 else None,
        "rmse": math.sqrt(energy_error / s.size),
        "mae": float(np.mean(np.abs(error))),
        "pearson_r": None if correlation is None else max(-1.0, min(1.0, correlation)),
        "prd_percent": 100 * math.sqrt(energy_error / energy_raw),
        "prdn_percent": 100 * math.sqrt(energy_error / variation),
        "lag_ms": 1e3 * lag / fs,
        "rmse_aligned": float(np.sqrt(np.mean(aligned**2))),
    }
