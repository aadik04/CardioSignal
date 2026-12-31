"""Recursive filters: Butterworth, Chebyshev, elliptic, Bessel and the notch filter.

Every family is a component of its own that contributes its design. Parameter checks and the two
ways of applying a filter are shared (:mod:`.common`), and so is the analysis of the response
(:mod:`.response`).
"""

from __future__ import annotations

import math

import numpy as np
from scipy import signal as sps

from ..core import (
    ALGORITHMS,
    Algorithm,
    AlgorithmDoc,
    DesignFacts,
    FrequencyMark,
    InvalidParameterError,
    ParameterSpec,
)
from .common import (
    BAND,
    HIGH,
    LOW,
    MODE,
    apply_sos,
    critical_frequencies,
    sos_group_delay,
    sos_response,
)

_ORDER_NOTE = (
    "Prototype order. Band-pass and band-stop responses have twice this order, and zero-phase "
    "filtering doubles the attenuation again."
)
_INPUTS = "Uniformly sampled signal without missing values; cutoffs below Nyquist."
#: Power halved: 10 log10(1/2).
HALF_POWER_DB = 10 * math.log10(0.5)

OPPENHEIM = "Oppenheim AV, Schafer RW. Discrete-Time Signal Processing."
PARKS = "Parks TW, Burrus CS. Digital Filter Design. Wiley, 1987."


def _order(default: int = 4) -> ParameterSpec:
    return ParameterSpec("order", "Order", "int", default, _ORDER_NOTE, "", minimum=1, maximum=12)


def _ripple(default: float, **options) -> ParameterSpec:
    return ParameterSpec("passband_ripple_db", "Passband ripple", "float", default,
                         "Maximum loss inside the passband for a single pass. Zero-phase mode "
                         "doubles it.", "dB", minimum=0.0, exclusive_minimum=True, maximum=6.0,
                         **options)


def _attenuation(**options) -> ParameterSpec:
    return ParameterSpec("stopband_attenuation_db", "Stopband attenuation", "float", 40.0,
                         "Minimum attenuation in the stopband for a single pass. Zero-phase mode "
                         "doubles it.", "dB", minimum=10.0, maximum=120.0, **options)


class SosFilter(Algorithm):
    """Common behaviour of filters realised as second-order sections."""

    category = "IIR"
    linear = True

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

    def group_delay(self, params, fs, frequencies):
        resolved = self.resolve(params)
        if resolved["mode"] == "zero_phase":
            return np.zeros(np.size(frequencies))
        return sos_group_delay(self.design(resolved, fs), fs, frequencies)


class BandFilter(SosFilter):
    """A filter with a response type and one or two cutoffs."""

    def edge(self, params) -> tuple[str, float | None]:
        """What the cutoff means in this design, and the gain there after one pass, in dB."""
        raise NotImplementedError

    def promises(self, params, passes: int) -> tuple[tuple[str, str], ...]:
        """Limits that the design guarantees."""
        return ()

    def design_facts(self, params, fs):
        resolved = self.resolve(params)
        passes = 2 if resolved["mode"] == "zero_phase" else 1
        cutoffs = np.atleast_1d(critical_frequencies(resolved, fs))
        meaning, level = self.edge(resolved)
        poles = resolved["order"] * cutoffs.size
        explanation = f"{poles} poles"
        if cutoffs.size == 2:
            explanation += f", order {resolved['order']} for each edge"
        return DesignFacts(
            poles, explanation, passes,
            tuple(FrequencyMark(float(f), "cutoff", meaning,
                                None if level is None else level * passes) for f in cutoffs),
            self.promises(resolved, passes),
        )


@ALGORITHMS.register
class ButterworthFilter(BandFilter):
    id = "butterworth"
    name = "Butterworth filter"
    parameters = (BAND, LOW, HIGH, _order(), MODE)
    doc = AlgorithmDoc(
        principle="The magnitude response is maximally flat in the passband and falls "
                  "monotonically, so amplitudes inside the band are preserved without ripple.",
        formula=r"|H(j\Omega)|^2 = \frac{1}{1 + (\Omega/\Omega_c)^{2N}}",
        inputs=_INPUTS,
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
        references=(
            "Butterworth S. On the theory of filter amplifiers. Experimental Wireless and the "
            "Wireless Engineer 1930; 7:536-541.",
            OPPENHEIM,
        ),
    )

    def design(self, params, fs):
        return sps.butter(params["order"], critical_frequencies(params, fs),
                          btype=params["band"], fs=fs, output="sos")

    def edge(self, params):
        return "half power in one pass", HALF_POWER_DB


@ALGORITHMS.register
class ChebyshevIFilter(BandFilter):
    id = "chebyshev1"
    name = "Chebyshev I filter"
    # 0.1 dB is a loss of 1.1 % per pass, so that two passes stay near 2 % of the amplitude.
    parameters = (BAND, LOW, HIGH, _order(), _ripple(0.1), MODE)
    doc = AlgorithmDoc(
        principle="The gain oscillates between 1 and a chosen lower limit inside the passband. "
                  "Allowing this ripple makes the transition steeper than that of a Butterworth "
                  "filter of equal order. The stopband falls without ripple.",
        formula=r"|H(j\Omega)|^2 = \frac{1}{1 + \varepsilon^2 T_N^2(\Omega/\Omega_c)},\quad "
                r"\varepsilon = \sqrt{10^{R_p/10} - 1}",
        inputs=_INPUTS,
        assumptions=("The cutoff is the end of the passband, where the loss equals the ripple. "
                     "It is not the -3 dB point, which lies further out.",),
        limitations=(
            "Passband ripple changes the amplitudes of different waves by different amounts, up "
            "to the stated ripple.",
            "The group delay peaks near the cutoff: the filter rings after each QRS complex, and "
            "causal mode distorts its shape.",
            "Equal cutoffs do not mean equal filters. Compare the measured -3 dB edges.",
        ),
        implementation="scipy.signal.cheby1 in second-order sections.",
        references=(OPPENHEIM, PARKS),
    )

    def design(self, params, fs):
        return sps.cheby1(params["order"], params["passband_ripple_db"],
                          critical_frequencies(params, fs), btype=params["band"], fs=fs,
                          output="sos")

    def edge(self, params):
        return "end of the passband", -params["passband_ripple_db"]

    def promises(self, params, passes):
        return (("Loss inside the passband",
                 f"at most {passes * params['passband_ripple_db']:g} dB"),)


@ALGORITHMS.register
class ChebyshevIIFilter(BandFilter):
    id = "chebyshev2"
    name = "Chebyshev II filter"
    # The cutoffs are stopband edges here. With order 6 and 40 dB these defaults put the -3 dB
    # points near 0.5 and 42 Hz, comparable to the other families, and stop 60 Hz mains.
    parameters = (
        BAND,
        ParameterSpec("low_hz", "Lower stopband edge", "float", 0.35,
                      "Frequency below which the stated attenuation holds. The passband begins "
                      "higher. Used by high-pass, band-pass and band-stop responses.", "Hz",
                      minimum=0.0, exclusive_minimum=True,
                      visible_when={"band": ("highpass", "bandpass", "bandstop")}),
        ParameterSpec("high_hz", "Upper stopband edge", "float", 60.0,
                      "Frequency above which the stated attenuation holds. The passband ends "
                      "lower. Used by low-pass, band-pass and band-stop responses.", "Hz",
                      minimum=0.0, exclusive_minimum=True,
                      visible_when={"band": ("lowpass", "bandpass", "bandstop")}),
        _order(6), _attenuation(), MODE,
    )
    doc = AlgorithmDoc(
        principle="The passband is flat and falls monotonically, as in a Butterworth filter, while "
                  "the stopband oscillates between zero and a chosen upper limit. The zeros in "
                  "the stopband make the transition steeper.",
        formula=r"|H(j\Omega)|^2 = \frac{1}{1 + \left[\varepsilon^2 "
                r"T_N^2(\Omega_s/\Omega)\right]^{-1}},\quad "
                r"\varepsilon = \frac{1}{\sqrt{10^{R_s/10} - 1}}",
        inputs=_INPUTS,
        assumptions=("The cutoff is the beginning of the stopband, where the attenuation reaches "
                     "the stated value. The -3 dB point lies inside it, towards the passband.",),
        limitations=(
            "Entering the cutoff of another family removes more of the ECG than intended, because "
            "the cutoff has another meaning here.",
            "The attenuation does not grow beyond the stated value far from the cutoff.",
            "Causal mode distorts the shape, as with every recursive filter.",
        ),
        implementation="scipy.signal.cheby2 in second-order sections.",
        references=(OPPENHEIM, PARKS),
    )

    def design(self, params, fs):
        return sps.cheby2(params["order"], params["stopband_attenuation_db"],
                          critical_frequencies(params, fs), btype=params["band"], fs=fs,
                          output="sos")

    def edge(self, params):
        return "beginning of the stopband", -params["stopband_attenuation_db"]

    def promises(self, params, passes):
        return (("Attenuation in the stopband",
                 f"at least {passes * params['stopband_attenuation_db']:g} dB"),)


@ALGORITHMS.register
class EllipticFilter(BandFilter):
    id = "elliptic"
    name = "Elliptic filter"
    parameters = (BAND, LOW, HIGH, _order(), _ripple(0.1), _attenuation(), MODE)
    doc = AlgorithmDoc(
        principle="Ripple in both the passband and the stopband gives the steepest transition that "
                  "is possible for a given order, ripple and attenuation.",
        formula=r"|H(j\Omega)|^2 = \frac{1}{1 + \varepsilon^2 R_N^2(\xi, \Omega/\Omega_c)}",
        inputs=_INPUTS + " The attenuation must exceed the ripple.",
        assumptions=("The cutoff is the end of the passband, where the loss equals the ripple.",
                     "R_N is the elliptic rational function; its selectivity follows from the "
                     "order, the ripple and the attenuation."),
        limitations=(
            "The steep transition has a price: the group delay varies strongly near the cutoff and "
            "the filter rings for long. Waves near the QRS complex suffer.",
            "Ripple changes the amplitudes inside the passband.",
            "The attenuation does not grow beyond the stated value.",
        ),
        implementation="scipy.signal.ellip in second-order sections.",
        references=(OPPENHEIM, PARKS),
    )

    def design(self, params, fs):
        ripple, attenuation = params["passband_ripple_db"], params["stopband_attenuation_db"]
        if ripple >= attenuation:
            raise InvalidParameterError("Stopband attenuation must exceed the passband ripple.")
        return sps.ellip(params["order"], ripple, attenuation, critical_frequencies(params, fs),
                         btype=params["band"], fs=fs, output="sos")

    def edge(self, params):
        return "end of the passband", -params["passband_ripple_db"]

    def promises(self, params, passes):
        return (
            ("Loss inside the passband", f"at most {passes * params['passband_ripple_db']:g} dB"),
            ("Attenuation in the stopband",
             f"at least {passes * params['stopband_attenuation_db']:g} dB"),
        )


@ALGORITHMS.register
class BesselFilter(BandFilter):
    id = "bessel"
    name = "Bessel filter"
    parameters = (
        BAND, LOW, HIGH, _order(),
        ParameterSpec("normalisation", "Cutoff defined by", "choice", "magnitude",
                      "magnitude makes the cutoff the -3 dB point, as in a Butterworth filter. "
                      "phase makes it the frequency at which the phase has turned half-way, and "
                      "the gain there then depends on the order.",
                      choices=("magnitude", "phase")),
        MODE,
    )
    doc = AlgorithmDoc(
        principle="The group delay is maximally flat around zero frequency, so the frequencies of "
                  "a wave inside the passband are delayed almost equally. A step passes nearly "
                  "without overshoot, which keeps waveforms in shape.",
        formula=r"H(s) = \frac{\theta_N(0)}{\theta_N(s/\Omega_0)},\quad "
                r"\theta_N(s) = \sum_{k=0}^{N} \frac{(2N-k)!}{2^{N-k}\,k!\,(N-k)!}\,s^k",
        inputs=_INPUTS,
        assumptions=("Low-pass response with a cutoff far below the Nyquist frequency. Only there "
                     "does the digital filter keep the flat group delay.",),
        limitations=(
            "The least selective family: the transition is wide, so mains or muscle noise just "
            "above the cutoff is hardly reduced, and the passband droops.",
            "The bilinear transform warps the frequency axis and weakens the flat delay as the "
            "cutoff approaches the Nyquist frequency.",
            "High-pass, band-pass and band-stop versions do not inherit the flat group delay.",
            "In zero-phase mode the advantage in phase disappears, since no family distorts the "
            "phase. The small overshoot remains.",
        ),
        implementation="scipy.signal.bessel in second-order sections.",
        references=(
            "Thomson WE. Delay networks having maximally flat frequency characteristics. "
            "Proceedings of the IEE, Part III 1949; 96(44):487-490.",
            PARKS,
        ),
    )

    def design(self, params, fs):
        norm = "mag" if params["normalisation"] == "magnitude" else "phase"
        return sps.bessel(params["order"], critical_frequencies(params, fs), btype=params["band"],
                          norm=norm, fs=fs, output="sos")

    def edge(self, params):
        if params["normalisation"] == "magnitude":
            return "half power in one pass", HALF_POWER_DB
        return "phase half-way turned", None


@ALGORITHMS.register
class ClassicalIIRFilter(BandFilter):
    """Combined component of versions up to 0.3.0, kept so that old experiments can be repeated."""

    id = "iir"
    name = "Chebyshev, elliptic and Bessel filters (combined)"
    superseded_by = ("chebyshev1", "chebyshev2", "elliptic", "bessel")
    parameters = (
        ParameterSpec("design", "Design", "choice", "cheby2",
                      "cheby1 has passband ripple, cheby2 has stopband ripple, elliptic has both "
                      "and the steepest transition, bessel has the most linear phase.",
                      choices=("cheby1", "cheby2", "elliptic", "bessel")),
        BAND, LOW, HIGH, _order(),
        _ripple(0.5, visible_when={"design": ("cheby1", "elliptic")}),
        _attenuation(visible_when={"design": ("cheby2", "elliptic")}),
        MODE,
    )
    doc = AlgorithmDoc(
        principle="The four families in one component. Use the separate components for new work; "
                  "with equal parameters they give identical results.",
        formula=r"|H(j\Omega)|^2 = \frac{1}{1 + \varepsilon^2 T_N^2(\Omega/\Omega_c)}"
                r"\quad\text{(Chebyshev I)}",
        inputs=_INPUTS,
        assumptions=(
            "The meaning of the cutoff depends on the design: passband edge at the ripple level "
            "for cheby1 and elliptic, stopband edge at the stated attenuation for cheby2, and "
            "phase-normalised for bessel.",
        ),
        limitations=("See the separate components.",),
        implementation="The separate components.",
    )
    _FAMILIES = {"cheby1": ChebyshevIFilter(), "cheby2": ChebyshevIIFilter(),
                 "elliptic": EllipticFilter(), "bessel": BesselFilter()}

    def _family(self, params):
        return self._FAMILIES[params["design"]], params | {"normalisation": "phase"}

    def design(self, params, fs):
        family, options = self._family(params)
        return family.design(options, fs)

    def edge(self, params):
        family, options = self._family(params)
        return family.edge(options)

    def promises(self, params, passes):
        family, options = self._family(params)
        return family.promises(options, passes)


@ALGORITHMS.register
class NotchFilter(SosFilter):
    id = "notch"
    name = "Notch filter"
    parameters = (
        ParameterSpec("frequency_hz", "Notch frequency", "float", 60.0,
                      "Frequency to remove: the local mains frequency, 50 or 60 Hz.", "Hz",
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
        limitations=("ECG content at the notch frequency is removed as well. Without mains "
                     "interference a notch only distorts.",
                     "The impulse response rings: a QRS complex excites a decaying oscillation.",
                     "Zero-phase mode widens the notch because it is applied twice."),
        implementation="scipy.signal.iirnotch, one second-order section per harmonic.",
        references=(OPPENHEIM,),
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

    def design_facts(self, params, fs):
        resolved = self.resolve(params)
        self.design(resolved, fs)  # refuses notches at or above the Nyquist frequency
        f0, quality = resolved["frequency_hz"], resolved["quality"]
        multiples = range(1, resolved["n_harmonics"] + 1)
        return DesignFacts(
            2 * len(multiples), "2 poles for each notch",
            2 if resolved["mode"] == "zero_phase" else 1,
            tuple(FrequencyMark(h * f0, "notch",
                                f"notch, {h * f0 / quality:.3g} Hz wide at -3 dB in one pass")
                  for h in multiples),
        )
