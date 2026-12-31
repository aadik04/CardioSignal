"""Spectral estimates with explicit scaling."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import signal as sps

from ..core import FloatArray, InvalidParameterError, as_signal, check_sampling_frequency


@dataclass(frozen=True)
class Spectrum:
    frequencies: FloatArray
    values: FloatArray
    settings: dict[str, float | int | str]


def amplitude_spectrum(x: FloatArray, fs: float, window: str = "hann") -> Spectrum:
    r"""One-sided amplitude spectrum of the whole segment after mean removal.

    .. math:: A_k = \frac{2\,|X_k|}{\sum_n w[n]}

    The factor 2 is omitted at 0 Hz and at the Nyquist bin. A sinusoid of amplitude ``A``
    centred on a bin therefore reads ``A``; between bins it reads less (scalloping loss).
    """
    signal, fs = as_signal(x), check_sampling_frequency(fs)
    w = sps.get_window(window, signal.size)
    spectrum = np.abs(np.fft.rfft((signal - signal.mean()) * w)) / np.sum(w)
    last = spectrum.size - 1 if signal.size % 2 == 0 else spectrum.size
    spectrum[1:last] *= 2.0
    return Spectrum(
        np.fft.rfftfreq(signal.size, 1.0 / fs), spectrum,
        {"window": window, "n_fft": signal.size, "resolution_hz": fs / signal.size},
    )


def power_spectral_density(
    x: FloatArray, fs: float, segment_s: float = 4.0, window: str = "hann"
) -> Spectrum:
    """Welch estimate in units^2/Hz with 50 % overlap and per-segment mean removal.

    ``segment_s`` sets the trade-off between resolution (1/segment_s) and variance. It is
    shortened to the signal length when necessary, which the returned settings show.
    """
    signal, fs = as_signal(x), check_sampling_frequency(fs)
    if not segment_s > 0:
        raise InvalidParameterError("The Welch segment length must be positive.")
    nperseg = min(signal.size, max(8, round(segment_s * fs)))
    f, pxx = sps.welch(signal, fs, window=window, nperseg=nperseg, noverlap=nperseg // 2,
                       detrend="constant", scaling="density")
    return Spectrum(
        f, pxx,
        {"window": window, "segment_samples": nperseg, "segment_s": nperseg / fs,
         "overlap": 0.5, "resolution_hz": fs / nperseg},
    )


@dataclass(frozen=True)
class Spectrogram:
    times: FloatArray
    frequencies: FloatArray
    #: Shape (frequencies, times), units^2/Hz.
    values: FloatArray
    settings: dict[str, float | int | str]


def spectrogram(
    x: FloatArray,
    fs: float,
    segment_s: float = 0.5,
    overlap: float = 0.75,
    max_columns: int | None = None,
) -> Spectrogram:
    """Short-time PSD with a Hann window. Only complete windows are returned.

    ``max_columns`` widens the hop for long signals so that the result stays displayable. The hop
    in use is returned; if it exceeds the window, some samples are not represented.
    """
    signal, fs = as_signal(x), check_sampling_frequency(fs)
    if not 0 <= overlap < 1:
        raise InvalidParameterError("Spectrogram overlap must be at least 0 and below 1.")
    nperseg = max(8, round(segment_s * fs))
    if nperseg > signal.size:
        raise InvalidParameterError("The spectrogram window is longer than the segment.")
    hop = max(1, round(nperseg * (1 - overlap)))
    if max_columns is not None:
        hop = max(hop, -(-(signal.size - nperseg) // max_columns))
    transform = sps.ShortTimeFFT(sps.get_window("hann", nperseg), hop, fs, scale_to="psd",
                                 fft_mode="onesided2X")
    p0 = transform.lower_border_end[1]
    p1 = transform.upper_border_begin(signal.size)[1]
    if p0 >= p1:
        # No complete window lies on this grid. With this hop the first one starts at sample 0.
        hop = max(1, nperseg // 2)
        transform = sps.ShortTimeFFT(sps.get_window("hann", nperseg), hop, fs, scale_to="psd",
                                     fft_mode="onesided2X")
        p0 = transform.lower_border_end[1]
        p1 = transform.upper_border_begin(signal.size)[1]
    values = transform.spectrogram(signal, detr="constant", p0=p0, p1=p1)
    times = transform.t(signal.size, p0=p0, p1=p1)
    return Spectrogram(
        times, transform.f, values,
        {"window": "hann", "segment_samples": nperseg, "hop_samples": hop,
         "resolution_hz": fs / nperseg, "resolution_s": nperseg / fs},
    )


def band_power(spectrum: Spectrum, low: float, high: float) -> float:
    """Integral of a PSD over ``[low, high)`` by the rectangle rule."""
    f = spectrum.frequencies
    mask = (f >= low) & (f < high)
    return float(np.sum(spectrum.values[mask]) * (f[1] - f[0]))


def mean_coherence(
    x: FloatArray, y: FloatArray, fs: float, low: float, high: float, segment_s: float = 2.0
) -> float | None:
    """Mean magnitude-squared coherence over a band.

    ``None`` if fewer than four averages are available: with a single segment coherence is
    identically one and carries no information.
    """
    nperseg = round(segment_s * fs)
    if nperseg < 8 or 1 + (x.size - nperseg) // (nperseg - nperseg // 2) < 4:
        return None
    # Undefined where a signal has no power at all. Those frequencies are left out below.
    with np.errstate(divide="ignore", invalid="ignore"):
        f, c = sps.coherence(x, y, fs, nperseg=nperseg, noverlap=nperseg // 2)
    mask = (f >= low) & (f <= high)
    values = c[mask]
    values = values[np.isfinite(values)]
    return float(np.mean(values)) if values.size else None
