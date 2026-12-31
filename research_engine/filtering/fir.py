"""Window-method FIR filters."""

from __future__ import annotations

import numpy as np
from scipy import signal as sps
from scipy.optimize import brentq

from ..core import (
    ALGORITHMS,
    Algorithm,
    AlgorithmDoc,
    DesignFacts,
    FloatArray,
    FrequencyMark,
    InvalidParameterError,
    NumericalInstabilityError,
    ParameterSpec,
    ProcessingResult,
)
from .common import BAND, HIGH, LOW, critical_frequencies

#: Approximate main-lobe transition width, in units of fs / N (Oppenheim & Schafer).
_TRANSITION = {"hamming": 3.3, "hann": 3.1, "blackman": 5.5}
#: Approximate attenuation of the stopband in dB for one pass (Oppenheim & Schafer).
_ATTENUATION = {"hamming": 53.0, "hann": 44.0, "blackman": 74.0}
#: Gains above which a design is reported, and above which it is refused.
_REPORTED_GAIN, _REFUSED_GAIN = 1.1, 10.0


def largest_gain(taps: FloatArray) -> float:
    """Highest magnitude of the frequency response for one pass."""
    return float(np.max(np.abs(np.fft.rfft(taps, max(8192, 4 * taps.size)))))


def kaiser_attenuation(beta: float) -> float:
    """Attenuation in dB that a Kaiser window reaches, the inverse of Kaiser's formula for beta."""
    if beta <= 0:
        return 21.0
    if beta >= sps.kaiser_beta(50.0):
        # Kaiser's formula has a small jump at 50 dB, which this keeps monotonic.
        return max(50.0, beta / 0.1102 + 8.7)
    return float(brentq(lambda a: sps.kaiser_beta(a) - beta, 21.0, 50.0))


def window_properties(window: str, beta: float) -> tuple[float, float]:
    """Attenuation in dB and transition width in units of ``fs / order``, both approximate."""
    if window != "kaiser":
        return _ATTENUATION[window], _TRANSITION[window]
    attenuation = kaiser_attenuation(beta)
    return attenuation, (attenuation - 7.95) / (2.285 * 2 * np.pi)


@ALGORITHMS.register
class WindowedFIRFilter(Algorithm):
    id = "fir"
    name = "Windowed FIR filter"
    category = "FIR"
    linear = True
    parameters = (
        BAND, LOW, HIGH,
        ParameterSpec("order", "Order", "int", 600,
                      "Filter order (number of taps minus one). Must be even, so that the delay "
                      "is a whole number of samples and every response type is realisable.", "",
                      minimum=2, maximum=20000),
        ParameterSpec("window", "Window", "choice", "hamming",
                      "Window applied to the ideal impulse response.",
                      choices=("hamming", "hann", "blackman", "kaiser")),
        ParameterSpec("kaiser_beta", "Kaiser beta", "float", 6.0,
                      "Shape of the Kaiser window: larger gives more attenuation and a wider "
                      "transition.", "", minimum=0.0, maximum=20.0,
                      visible_when={"window": ("kaiser",)}),
        ParameterSpec("mode", "Processing mode", "choice", "delay_compensated",
                      "delay_compensated applies the filter once and removes its constant delay "
                      "of order/2 samples (offline). causal keeps the delay, as a real-time "
                      "system would. zero_phase filters forward and backward, applying the "
                      "magnitude response twice (offline).",
                      choices=("delay_compensated", "causal", "zero_phase")),
    )
    doc = AlgorithmDoc(
        principle="The ideal impulse response is truncated by a window. The symmetric result has "
                  "exactly linear phase: every frequency is delayed equally, so waveforms are "
                  "shifted but not distorted by phase.",
        formula=r"y[n] = \sum_{k=0}^{M} h[k]\,x[n-k],\quad h[k] = w[k]\,h_{ideal}[k - M/2]",
        inputs="Uniformly sampled signal; cutoffs below Nyquist; even order.",
        assumptions=("The cutoff is the -6 dB point of a single pass.",),
        limitations=(
            "The transition width is inversely proportional to the order M, about 3.3 fs/M for a "
            "Hamming window. A sharp 0.5 Hz high-pass at 360 Hz therefore needs an order in the "
            "thousands.",
            "The window fixes the attenuation, about 44 dB (Hann), 53 dB (Hamming) or 74 dB "
            "(Blackman). A higher order narrows the transition but does not raise it.",
            "Causal mode delays the signal by order/2 samples.",
            "The design is scaled to a gain of one at 0 Hz (low-pass, band-stop), at the Nyquist "
            "frequency (high-pass) or in the middle of the band (band-pass). A band-stop filter "
            "whose lower edge the order cannot resolve has almost no gain at 0 Hz before scaling, "
            "so the scaling amplifies everything else. Gains above 1.1 are reported and gains "
            "above 10 are refused.",
        ),
        implementation="scipy.signal.firwin with FFT convolution (scipy.signal.oaconvolve).",
        references=(
            "Oppenheim AV, Schafer RW. Discrete-Time Signal Processing.",
            "Kaiser JF. Nonrecursive digital filter design using the I0-sinh window function. "
            "Proc. IEEE Int. Symp. Circuits and Systems 1974; 20-23.",
            "Harris FJ. On the use of windows for harmonic analysis with the discrete Fourier "
            "transform. Proceedings of the IEEE 1978; 66(1):51-83.",
        ),
    )

    def check(self, params, fs):
        critical_frequencies(params, fs)
        if params["order"] % 2:
            raise InvalidParameterError(
                "The FIR order must be even. Odd orders force a zero at the Nyquist frequency, "
                "which high-pass and band-stop filters cannot have."
            )

    def design(self, params, fs):
        window = params["window"]
        return sps.firwin(
            params["order"] + 1, critical_frequencies(params, fs), pass_zero=params["band"],
            window=("kaiser", params["kaiser_beta"]) if window == "kaiser" else window, fs=fs,
        )

    def _apply(self, x, fs, params, reference):
        taps = self.design(params, fs)
        order, half = params["order"], params["order"] // 2
        mode = params["mode"]
        warnings: list[str] = []
        attenuation, factor = window_properties(params["window"], params["kaiser_beta"])
        width = factor * fs / order
        narrowest = np.min(np.atleast_1d(critical_frequencies(params, fs)))
        if width > 2 * narrowest:
            warnings.append(
                f"The transition band is about {width:.2f} Hz wide, much wider than the "
                f"{narrowest:g} Hz cutoff. The filter will not separate that edge; increase the "
                "order or use an IIR filter for it."
            )
        gain = largest_gain(taps)
        if gain > _REFUSED_GAIN:
            raise NumericalInstabilityError(
                f"This design amplifies some frequencies {gain:.3g} times, because its order is "
                "too low for the lower band edge. Increase the order or raise the lower cutoff."
            )
        if gain > _REPORTED_GAIN:
            warnings.append(
                f"The filter amplifies some frequencies up to {gain:.3g} times in one pass, "
                "because its order is too low for the band edges. Increase the order."
            )
        if order >= x.size:
            warnings.append("The filter is longer than the segment; edges dominate the output.")

        def once(values):
            """Causal pass whose history is a constant equal to the first sample."""
            padded = np.concatenate((np.full(order, values[0]), values))
            return sps.oaconvolve(padded, taps, mode="valid")

        diagnostics = {"transition_width_hz": width, "stopband_attenuation_db": attenuation,
                       "delay_s": half / fs}
        if mode == "causal":
            diagnostics["boundary"] = "starts as if the first sample had always been present"
            return ProcessingResult(once(x), "causal", diagnostics=diagnostics, warnings=warnings,
                                    delay_samples=float(half), transient_samples=order)
        # Odd extension continues level and slope across both ends of the segment.
        diagnostics["boundary"] = "odd extension at both ends"
        pad = min(order if mode == "zero_phase" else half, x.size - 1)
        extended = np.concatenate((2 * x[0] - x[pad:0:-1], x, 2 * x[-1] - x[-2 : -pad - 2 : -1]))
        passes = 2 if mode == "zero_phase" else 1
        for _ in range(passes):
            # Edge-hold only matters when the segment is shorter than the filter.
            held = np.pad(extended, half, mode="edge")
            extended = sps.oaconvolve(held, taps, mode="valid")
        output = extended[pad : pad + x.size]
        return ProcessingResult(output, "offline_zero_phase", diagnostics=diagnostics,
                                warnings=warnings, delay_samples=0.0,
                                transient_samples=half * passes)

    def frequency_response(self, params, fs, frequencies):
        resolved = self.resolve(params)
        self.check(resolved, fs)
        taps = self.design(resolved, fs)
        _, h = sps.freqz(taps, worN=np.asarray(frequencies, dtype=np.float64), fs=fs)
        if resolved["mode"] == "causal":
            return h
        # Removing the delay leaves the real zero-phase amplitude, which may be negative.
        half = resolved["order"] / 2
        amplitude = (h * np.exp(2j * np.pi * np.asarray(frequencies) / fs * half)).real
        if resolved["mode"] == "zero_phase":
            amplitude = amplitude**2
        return amplitude.astype(np.complex128)

    def group_delay(self, params, fs, frequencies):
        resolved = self.resolve(params)
        delay = resolved["order"] / 2 if resolved["mode"] == "causal" else 0.0
        return np.full(np.size(frequencies), delay)

    def design_facts(self, params, fs):
        resolved = self.resolve(params)
        self.check(resolved, fs)
        order, passes = resolved["order"], 2 if resolved["mode"] == "zero_phase" else 1
        attenuation, width = window_properties(resolved["window"], resolved["kaiser_beta"])
        return DesignFacts(
            order, f"{order + 1} taps", passes,
            tuple(FrequencyMark(float(f), "cutoff", "half amplitude in one pass",
                                passes * 20 * np.log10(0.5))
                  for f in np.atleast_1d(critical_frequencies(resolved, fs))),
            (("Transition width", f"about {width * fs / order:.3g} Hz"),
             ("Attenuation in the stopband", f"about {passes * attenuation:.0f} dB")),
        )
