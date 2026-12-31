"""Rational-ratio resampling with anti-aliasing."""

from __future__ import annotations

from fractions import Fraction

from scipy import signal as sps

from ..core import FloatArray, SamplingError, as_signal, check_sampling_frequency


def resample(x: FloatArray, fs_in: float, fs_out: float) -> FloatArray:
    """Resample ``x`` from ``fs_in`` to ``fs_out`` Hz.

    Uses :func:`scipy.signal.resample_poly`, whose zero-phase FIR low-pass (Kaiser window)
    sits at the lower of the two Nyquist frequencies, so downsampling does not alias. The
    frequency ratio must be exactly representable by integers up to 1000, because even a tiny rate
    error accumulates into a timing drift over a long recording. The signal is extended
    linearly between its end points to limit edge transients.
    """
    signal = as_signal(x)
    fs_in, fs_out = check_sampling_frequency(fs_in), check_sampling_frequency(fs_out)
    if fs_in == fs_out:
        return signal
    ratio = Fraction(fs_out / fs_in).limit_denominator(1000)
    if ratio.numerator == 0 or abs(float(ratio) * fs_in - fs_out) > 1e-9 * fs_out:
        raise SamplingError(
            f"Resampling from {fs_in:g} Hz to {fs_out:g} Hz needs an integer ratio up to 1000."
        )
    return sps.resample_poly(signal, ratio.numerator, ratio.denominator, padtype="line")
