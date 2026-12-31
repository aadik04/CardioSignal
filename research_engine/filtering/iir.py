"""Recursive filters: Butterworth, other classical designs and the notch filter."""

from __future__ import annotations

import numpy as np
from scipy import signal as sps

from ..core import ALGORITHMS, Algorithm, AlgorithmDoc, InvalidParameterError, ParameterSpec
from .common import BAND, HIGH, LOW, MODE, apply_sos, critical_frequencies, sos_response

_ORDER_NOTE = (
    "Prototype order. Band-pass and band-stop responses have twice this order, and zero-phase "
    "filtering doubles the attenuation again."
)


class SosFilter(Algorithm):
    """Common behaviour of filters realised as second-order sections."""

    def design(self, params, fs):
        """Return the ``(sections, 6)`` coefficient array."""
        raise NotImplementedError

    def check(self, params, fs):
        self.design(params, fs)

    def _apply(self, x, fs, params, reference):
        return apply_sos(x, self.design(params, fs), fs, params["mode"])

    def frequency_response(self, params, fs, frequencies):
        resolved = self.resolve(params)
        return sos_response(self.design(resolved, fs), fs, frequencies, resolved["mode"])


@ALGORITHMS.register
class ButterworthFilter(SosFilter):
    id = "butterworth"
    name = "Butterworth filter"
    category = "IIR"
    parameters = (
        BAND, LOW, HIGH,
        ParameterSpec("order", "Order", "int", 4, _ORDER_NOTE, "", minimum=1, maximum=12),
        MODE,
    )
    doc = AlgorithmDoc(
        principle="The magnitude response is maximally flat in the passband and falls "
                  "monotonically, so amplitudes inside the band are preserved without ripple.",
        formula=r"|H(j\Omega)|^2 = \frac{1}{1 + (\Omega/\Omega_c)^{2N}}",
        inputs="Uniformly sampled signal without missing values; cutoffs below Nyquist.",
        assumptions=("Signal and noise occupy different frequency bands.",
                     "The cutoff is the -3 dB point of a single pass."),
        limitations=(
            "The QRS complex overlaps EMG and powerline bands, so a low upper cutoff flattens "
            "the R peak.",
            "Zero-phase mode applies the response twice: the cutoff becomes the -6 dB point.",
            "Causal mode shifts and distorts waves because the group delay varies with "
            "frequency; a high-pass near 0.5 Hz can deform the ST segment.",
        ),
        implementation="scipy.signal.butter in second-order sections (bilinear transform with "
                       "pre-warping), applied with sosfiltfilt or sosfilt.",
        references=("Oppenheim AV, Schafer RW. Discrete-Time Signal Processing.",),
    )

    def design(self, params, fs):
        return sps.butter(params["order"], critical_frequencies(params, fs),
                          btype=params["band"], fs=fs, output="sos")


@ALGORITHMS.register
class ClassicalIIRFilter(SosFilter):
    id = "iir"
    name = "Chebyshev, elliptic and Bessel filters"
    category = "IIR"
    parameters = (
        ParameterSpec("design", "Design", "choice", "cheby2",
                      "cheby1 has passband ripple, cheby2 has stopband ripple, elliptic has both "
                      "and the steepest transition, bessel has the most linear phase.",
                      choices=("cheby1", "cheby2", "elliptic", "bessel")),
        BAND, LOW, HIGH,
        ParameterSpec("order", "Order", "int", 4, _ORDER_NOTE, "", minimum=1, maximum=12),
        ParameterSpec("passband_ripple_db", "Passband ripple", "float", 0.5,
                      "Maximum loss inside the passband for a single pass.", "dB",
                      minimum=0.0, exclusive_minimum=True, maximum=6.0,
                      visible_when={"design": ("cheby1", "elliptic")}),
        ParameterSpec("stopband_attenuation_db", "Stopband attenuation", "float", 40.0,
                      "Minimum attenuation in the stopband for a single pass.", "dB",
                      minimum=10.0, maximum=120.0,
                      visible_when={"design": ("cheby2", "elliptic")}),
        MODE,
    )
    doc = AlgorithmDoc(
        principle="Allowing ripple in the passband (Chebyshev I), the stopband (Chebyshev II) or "
                  "both (elliptic) gives a steeper transition than Butterworth at equal order. "
                  "Bessel designs trade steepness for nearly constant group delay.",
        formula=r"|H(j\Omega)|^2 = \frac{1}{1 + \varepsilon^2 T_N^2(\Omega/\Omega_c)}"
                r"\quad\text{(Chebyshev I)}",
        inputs="Uniformly sampled signal; cutoffs below Nyquist.",
        assumptions=(
            "The meaning of the cutoff depends on the design: passband edge at the ripple level "
            "for cheby1 and elliptic, stopband edge at the stated attenuation for cheby2, and "
            "phase-normalised for bessel.",
        ),
        limitations=(
            "Because the cutoff is defined differently, designs with equal cutoffs are not "
            "directly comparable. Inspect the plotted response.",
            "Steep designs ring after the QRS complex.",
            "The Bessel phase property is weakened by the bilinear transform.",
        ),
        implementation="scipy.signal.iirfilter in second-order sections.",
        references=("Oppenheim AV, Schafer RW. Discrete-Time Signal Processing.",),
    )
    _FTYPES = {"cheby1": "cheby1", "cheby2": "cheby2", "elliptic": "ellip", "bessel": "bessel"}

    def design(self, params, fs):
        kind = params["design"]
        ripple, attenuation = params["passband_ripple_db"], params["stopband_attenuation_db"]
        if kind == "elliptic" and ripple >= attenuation:
            raise InvalidParameterError("Stopband attenuation must exceed the passband ripple.")
        return sps.iirfilter(
            params["order"], critical_frequencies(params, fs), btype=params["band"],
            ftype=self._FTYPES[kind], fs=fs, output="sos",
            rp=ripple if kind in ("cheby1", "elliptic") else None,
            rs=attenuation if kind in ("cheby2", "elliptic") else None,
        )


@ALGORITHMS.register
class NotchFilter(SosFilter):
    id = "notch"
    name = "Notch filter"
    category = "IIR"
    parameters = (
        ParameterSpec("frequency_hz", "Notch frequency", "float", 60.0,
                      "Frequency to remove: the local mains frequency.", "Hz",
                      minimum=0.0, exclusive_minimum=True),
        ParameterSpec("quality", "Quality factor", "float", 30.0,
                      "Notch frequency divided by its -3 dB bandwidth. Higher is narrower and "
                      "rings longer.", "", minimum=0.5, maximum=500.0),
        ParameterSpec("n_harmonics", "Harmonics", "int", 1,
                      "Number of notches at multiples of the notch frequency.", "", minimum=1,
                      maximum=10),
        MODE,
    )
    doc = AlgorithmDoc(
        principle="A pair of zeros on the unit circle removes one frequency exactly; poles just "
                  "inside the circle restore unity gain elsewhere.",
        formula=r"H(z) = b\,\frac{1 - 2\cos\omega_0 z^{-1} + z^{-2}}"
                r"{1 - 2b\cos\omega_0 z^{-1} + (2b-1)z^{-2}},\quad "
                r"b = \frac{1}{1 + \tan(\Delta\omega/2)},\ \Delta\omega = \omega_0/Q",
        inputs="The interference frequency, which must be known.",
        assumptions=("The mains frequency is constant and equals the notch frequency.",
                     "Every harmonic uses the same quality factor."),
        limitations=("ECG content at the notch frequency is removed as well.",
                     "The impulse response rings: a QRS complex excites a decaying oscillation.",
                     "Zero-phase mode widens the notch because it is applied twice."),
        implementation="scipy.signal.iirnotch, one second-order section per harmonic.",
    )

    def design(self, params, fs):
        f0, nyquist = params["frequency_hz"], fs / 2
        top = f0 * params["n_harmonics"]
        if top >= nyquist:
            raise InvalidParameterError(
                f"The notch at {top:g} Hz is not below the Nyquist frequency ({nyquist:g} Hz)."
            )
        sections = [
            np.concatenate(sps.iirnotch(h * f0, params["quality"], fs=fs))
            for h in range(1, params["n_harmonics"] + 1)
        ]
        return np.asarray(sections)
