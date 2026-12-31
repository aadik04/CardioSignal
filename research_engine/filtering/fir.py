"""Window-method FIR filters."""

from __future__ import annotations

import numpy as np
from scipy import signal as sps

from ..core import (
    ALGORITHMS,
    Algorithm,
    AlgorithmDoc,
    InvalidParameterError,
    ParameterSpec,
    ProcessingResult,
)
from .common import BAND, HIGH, LOW, critical_frequencies

#: Approximate main-lobe transition width, in units of fs / N (Oppenheim & Schafer).
_TRANSITION = {"hamming": 3.3, "hann": 3.1, "blackman": 5.5}


@ALGORITHMS.register
class WindowedFIRFilter(Algorithm):
    id = "fir"
    name = "Windowed FIR filter"
    category = "FIR"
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
            "The transition width is about 3.3 fs/M for a Hamming window. A sharp 0.5 Hz "
            "high-pass at 360 Hz therefore needs an order in the thousands.",
            "Causal mode delays the signal by order/2 samples.",
        ),
        implementation="scipy.signal.firwin with FFT convolution (scipy.signal.oaconvolve).",
        references=("Oppenheim AV, Schafer RW. Discrete-Time Signal Processing.",),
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
        width = _TRANSITION.get(params["window"], 3.6) * fs / order
        narrowest = np.min(np.atleast_1d(critical_frequencies(params, fs)))
        if width > 2 * narrowest:
            warnings.append(
                f"The transition band is about {width:.2f} Hz wide, much wider than the "
                f"{narrowest:g} Hz cutoff. The filter will not separate that edge; increase the "
                "order or use an IIR filter for it."
            )
        if order >= x.size:
            warnings.append("The filter is longer than the segment; edges dominate the output.")

        def once(values):
            """Causal pass whose history is a constant equal to the first sample."""
            padded = np.concatenate((np.full(order, values[0]), values))
            return sps.oaconvolve(padded, taps, mode="valid")

        diagnostics = {"transition_width_hz": width, "delay_s": half / fs}
        if mode == "causal":
            return ProcessingResult(once(x), "causal", diagnostics=diagnostics, warnings=warnings,
                                    delay_samples=float(half), transient_samples=order)
        # Odd extension continues level and slope across both ends of the segment.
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
