"""Every filter family against its defining equation, evaluated here without SciPy's designs.

The digital filters come from analogue prototypes through the bilinear transform. A digital
frequency f therefore corresponds to the analogue frequency tan(pi f / fs), and after pre-warping
the prototype is evaluated at the ratio of two such values.
"""

import math

import numpy as np
import pytest
from scipy import special

from research_engine.core import ALGORITHMS, InvalidParameterError, NumericalInstabilityError

FS = 360.0
IIR = ("butterworth", "chebyshev1", "chebyshev2", "elliptic", "bessel")


def algorithm(name):
    return ALGORITHMS.get(name)


def gain(name, frequencies, fs=FS, **params):
    values = algorithm(name).frequency_response({"mode": "causal"} | params, fs,
                                                np.asarray(frequencies, dtype=float))
    return np.abs(values)


def warp(f, fs=FS):
    return np.tan(np.pi * np.asarray(f, dtype=float) / fs)


def lowpass_ratio(f, high):
    return warp(f) / warp(high)


def highpass_ratio(f, low):
    return warp(low) / warp(f)


def bandpass_ratio(f, low, high):
    centre, width = warp(low) * warp(high), warp(high) - warp(low)
    return np.abs(warp(f) ** 2 - centre) / (warp(f) * width)


def bandstop_ratio(f, low, high):
    return 1 / bandpass_ratio(f, low, high)


BANDS = {
    "lowpass": ({"high_hz": 40.0}, lambda f: lowpass_ratio(f, 40.0)),
    "highpass": ({"low_hz": 5.0}, lambda f: highpass_ratio(f, 5.0)),
    "bandpass": ({"low_hz": 5.0, "high_hz": 40.0}, lambda f: bandpass_ratio(f, 5.0, 40.0)),
    "bandstop": ({"low_hz": 45.0, "high_hz": 75.0}, lambda f: bandstop_ratio(f, 45.0, 75.0)),
}
PROBES = np.array([1.0, 3.0, 5.0, 9.0, 17.0, 33.0, 40.0, 47.0, 58.0, 71.0, 90.0, 140.0, 175.0])


def chebyshev(order, x):
    """T_N(x) from its trigonometric and hyperbolic definition."""
    x = np.asarray(x, dtype=float)
    inside = np.abs(x) <= 1
    return np.where(inside, np.cos(order * np.arccos(np.clip(x, -1, 1))),
                    np.cosh(order * np.arccosh(np.maximum(np.abs(x), 1))))


@pytest.mark.parametrize("band", BANDS)
@pytest.mark.parametrize("order", [1, 2, 5])
class TestDefiningEquations:
    def test_butterworth(self, band, order):
        params, ratio = BANDS[band]
        expected = 1 / np.sqrt(1 + ratio(PROBES) ** (2 * order))
        assert gain("butterworth", PROBES, band=band, order=order, **params) == pytest.approx(
            expected, abs=1e-9)

    def test_chebyshev1(self, band, order):
        params, ratio = BANDS[band]
        squared = 10 ** (0.5 / 10) - 1
        expected = 1 / np.sqrt(1 + squared * chebyshev(order, ratio(PROBES)) ** 2)
        assert gain("chebyshev1", PROBES, band=band, order=order, passband_ripple_db=0.5,
                    **params) == pytest.approx(expected, abs=1e-9)

    def test_chebyshev2(self, band, order):
        params, ratio = BANDS[band]
        squared = 1 / (10 ** (30 / 10) - 1)
        inner = squared * chebyshev(order, 1 / ratio(PROBES)) ** 2
        expected = np.sqrt(inner / (1 + inner))
        assert gain("chebyshev2", PROBES, band=band, order=order, stopband_attenuation_db=30.0,
                    **params) == pytest.approx(expected, abs=1e-9)

    def test_bessel(self, band, order):
        """Reverse Bessel polynomial with the cutoff scaled to half power."""
        params, ratio = BANDS[band]
        coefficients = [math.factorial(2 * order - k) / (2 ** (order - k) * math.factorial(k)
                        * math.factorial(order - k)) for k in range(order + 1)]

        def prototype(x):
            powers = np.asarray(x)[..., None] * 1j
            return np.abs(coefficients[0] / sum(c * powers[..., 0] ** k
                                                for k, c in enumerate(coefficients)))

        low, high = 0.1, 20.0
        for _ in range(200):  # bisection for the half-power frequency
            middle = (low + high) / 2
            low, high = (middle, high) if prototype(middle) > math.sqrt(0.5) else (low, middle)
        assert gain("bessel", PROBES, band=band, order=order, **params) == pytest.approx(
            prototype(ratio(PROBES) * low), abs=1e-7)


class TestElliptic:
    PARAMS = {"band": "lowpass", "high_hz": 40.0, "passband_ripple_db": 0.5,
              "stopband_attenuation_db": 50.0}

    @pytest.mark.parametrize("order", [2, 3, 4, 6])
    def test_ripple_attenuation_and_selectivity(self, order):
        """The stopband edge must satisfy the degree equation of elliptic filters."""
        passband = gain("elliptic", np.linspace(0.01, 40, 20001), order=order, **self.PARAMS)
        assert 20 * np.log10(passband.max()) == pytest.approx(0, abs=1e-4)
        assert 20 * np.log10(passband.min()) == pytest.approx(-0.5, abs=1e-4)
        k1 = math.sqrt((10**0.05 - 1) / (10**5 - 1))
        target = special.ellipk(1 - k1**2) / special.ellipk(k1**2) / order
        low, high = 1e-9, 1 - 1e-12  # the modulus k = passband edge / stopband edge
        for _ in range(200):
            k = (low + high) / 2
            low, high = ((k, high) if special.ellipk(1 - k * k) / special.ellipk(k * k) > target
                         else (low, k))
        edge = FS / np.pi * math.atan(warp(40.0) / low)
        beyond = 20 * np.log10(gain("elliptic", np.linspace(edge, 179.9, 20001), order=order,
                                    **self.PARAMS))
        assert beyond.max() == pytest.approx(-50, abs=1e-3)
        assert 20 * np.log10(gain("elliptic", [edge * 0.99], order=order, **self.PARAMS)[0]) > -50

    def test_is_the_steepest_family(self):
        at = {name: gain(name, [55.0], order=4, band="lowpass", high_hz=40.0, **options)[0]
              for name, options in {
                  "butterworth": {}, "bessel": {}, "chebyshev1": {"passband_ripple_db": 0.5},
                  "elliptic": {"passband_ripple_db": 0.5}}.items()}
        assert at["elliptic"] < at["chebyshev1"] < at["butterworth"] < at["bessel"]



class TestRippleBehaviour:
    def test_chebyshev1_touches_both_limits_inside_the_passband(self):
        values = 20 * np.log10(gain("chebyshev1", np.linspace(0.01, 40, 40001), order=5,
                                    band="lowpass", passband_ripple_db=1.0))
        turning = np.flatnonzero(np.diff(np.sign(np.diff(values))))
        assert turning.size == 4  # T_5 has four extrema inside (-1, 1), of which two lie above 0
        assert values.max() == pytest.approx(0, abs=1e-5)
        assert values.min() == pytest.approx(-1, abs=1e-5)

    def test_chebyshev2_ripples_only_in_the_stopband(self):
        passband = gain("chebyshev2", np.linspace(0.1, 45, 2000), order=5, band="lowpass",
                        high_hz=60.0)
        assert np.all(np.diff(passband) < 1e-14)  # up to rounding
        stopband = 20 * np.log10(gain("chebyshev2", np.linspace(60, 179.9, 40001), order=5,
                                      band="lowpass", high_hz=60.0) + 1e-300)
        assert stopband.max() == pytest.approx(-40, abs=1e-3)
        assert np.count_nonzero(np.diff(np.sign(np.diff(stopband))) < 0) >= 2

    @pytest.mark.parametrize("name", ["butterworth", "bessel"])
    def test_other_families_are_monotonic(self, name):
        values = gain(name, np.linspace(0.1, 179, 4000), order=6, band="lowpass", high_hz=40.0)
        assert np.all(np.diff(values) < 1e-12)

    def test_two_passes_double_every_level(self):
        f = np.linspace(1, 170, 500)
        for name in IIR:
            once = gain(name, f, band="lowpass", high_hz=60.0)
            twice = gain(name, f, band="lowpass", high_hz=60.0, mode="zero_phase")
            assert twice == pytest.approx(once**2, abs=1e-12)


class TestStepAndImpulse:
    N = 3600

    @staticmethod
    def overshoot(name, fs, **params):
        x = np.zeros(round(2 * fs))
        x[round(fs / 2):] = 1
        y = algorithm(name).process(x, fs, {"mode": "causal", "band": "lowpass",
                                            "high_hz": 20.0} | params).output
        assert y[-1] == pytest.approx(1, abs=1e-6)
        return y.max() - 1

    def test_overshoot_of_a_step(self):
        """Textbook values for order 4: Butterworth 10.8 %, Bessel 0.84 %.

        They belong to the analogue filters and are reached when the sampling frequency is high.
        """
        assert self.overshoot("butterworth", 20000.0) == pytest.approx(0.1083, abs=0.0005)
        assert self.overshoot("bessel", 20000.0) == pytest.approx(0.0084, abs=0.0001)

    def test_the_bilinear_transform_weakens_the_bessel_property(self):
        """Documented limitation: at 360 Hz the overshoot is larger, yet far below Butterworth."""
        value = self.overshoot("bessel", FS)
        assert 0.0084 < value < 0.2 * self.overshoot("butterworth", FS)

    def test_first_order_step_is_an_exponential(self):
        x = np.zeros(self.N)
        x[600:] = 1
        y = algorithm("butterworth").process(
            x, FS, {"mode": "causal", "band": "lowpass", "high_hz": 5.0, "order": 1}).output
        c = warp(5.0)
        pole = (1 - c) / (1 + c)
        n = np.arange(self.N - 600)
        assert y[600:] == pytest.approx(1 - pole**n / (1 + c), abs=1e-9)

    @pytest.mark.parametrize("name", IIR)
    def test_impulse_response_is_causal_or_symmetric(self, name):
        x = np.zeros(self.N + 1)
        x[self.N // 2] = 1
        filters = algorithm(name)
        causal = filters.process(x, FS, {"mode": "causal", "band": "lowpass"}).output
        assert np.all(causal[: self.N // 2] == 0)
        assert np.abs(causal[self.N // 2:]).max() > 0.01
        both = filters.process(x, FS, {"mode": "zero_phase", "band": "lowpass"}).output
        assert both == pytest.approx(both[::-1], abs=1e-12)
        assert np.argmax(both) == self.N // 2

    @pytest.mark.parametrize("name", IIR)
    def test_impulse_spectrum_equals_the_published_response(self, name):
        x = np.zeros(36000)
        x[0] = 0
        x[1] = 1
        params = {"mode": "causal", "low_hz": 2.0, "high_hz": 50.0}
        y = algorithm(name).process(x, FS, params).output
        f = np.fft.rfftfreq(x.size, 1 / FS)[100:-100]
        spectrum = np.fft.rfft(y)[100:-100] * np.exp(2j * np.pi * f / FS)
        assert spectrum == pytest.approx(algorithm(name).frequency_response(params, FS, f),
                                         abs=1e-6)


class TestNotch:
    @pytest.mark.parametrize("f0", [50.0, 60.0])
    @pytest.mark.parametrize("quality", [5.0, 30.0, 100.0])
    def test_depth_width_and_unit_gain(self, f0, quality):
        def response(f):
            return gain("notch", f, frequency_hz=f0, quality=quality)

        assert response([f0])[0] < 1e-12
        assert response([1e-9, FS / 2 - 1e-9]) == pytest.approx([1, 1], abs=1e-9)
        f = np.linspace(f0 * (1 - 1 / quality), f0 * (1 + 1 / quality), 200001)
        below = f[response(f) < math.sqrt(0.5)]
        assert below[-1] - below[0] == pytest.approx(f0 / quality, rel=1e-3)

    def test_ringing_decays_with_the_bandwidth(self):
        """The envelope falls as the radius of the poles, about exp(-pi * bandwidth * t)."""
        x = np.zeros(7200)
        x[720] = 1
        y = algorithm("notch").process(x, FS, {"mode": "causal", "quality": 30.0}).output
        first, later = np.abs(y[760:800]).max(), np.abs(y[1120:1160]).max()  # 1 s apart
        assert math.log(first / later) == pytest.approx(math.pi * 2.0, rel=0.03)

    def test_harmonics(self):
        assert gain("notch", [50.0, 100.0, 150.0], frequency_hz=50.0, n_harmonics=3) == (
            pytest.approx([0, 0, 0], abs=1e-12))
        with pytest.raises(InvalidParameterError, match="Nyquist"):
            algorithm("notch").process(np.ones(1000), 250.0,
                                       {"frequency_hz": 50.0, "n_harmonics": 3})

    def test_without_mains_it_only_distorts(self, ecg):
        x = ecg.channel(0)
        y = algorithm("notch").process(x, ecg.fs).output
        assert 0 < np.sqrt(np.mean((x - y) ** 2)) < 0.01 * np.ptp(x)


class TestFirWindows:
    ORDER = 400

    @pytest.mark.parametrize(("window", "attenuation", "width"), [
        ("hann", 44, 3.1), ("hamming", 53, 3.3), ("blackman", 74, 5.5)])
    def test_textbook_attenuation_and_transition(self, window, attenuation, width):
        f = np.linspace(40, 170, 50001)
        level = 20 * np.log10(gain("fir", f, band="lowpass", high_hz=40.0, order=self.ORDER,
                                   window=window) + 1e-300)
        half_width = width * FS / self.ORDER / 2
        assert level[f > 40 + half_width * 1.05].max() == pytest.approx(-attenuation, abs=2.5)
        inside = 20 * np.log10(gain("fir", np.linspace(0.1, 40 - half_width * 1.05, 5000),
                                    band="lowpass", high_hz=40.0, order=self.ORDER, window=window))
        assert np.abs(inside).max() < 0.06

    @pytest.mark.parametrize("beta", [3.0, 6.0, 10.0])
    def test_kaiser_statement_is_what_the_filter_does(self, beta):
        params = {"band": "lowpass", "high_hz": 60.0, "window": "kaiser", "kaiser_beta": beta,
                  "order": self.ORDER, "mode": "causal"}
        result = algorithm("fir").process(np.zeros(4000), FS, params).diagnostics
        f = np.linspace(60 + result["transition_width_hz"] / 2 * 1.02, 175, 50001)
        level = 20 * np.log10(gain("fir", f, **params) + 1e-300).max()
        assert level == pytest.approx(-result["stopband_attenuation_db"], abs=2)

    def test_impulse_response_is_finite_symmetric_and_delayed(self):
        x = np.zeros(2001)
        x[500] = 1
        y = algorithm("fir").process(x, FS, {"mode": "causal", "order": 200}).output
        taps = y[500:701]
        assert np.all(np.abs(y[701:]) < 1e-15)
        assert taps == pytest.approx(taps[::-1], abs=1e-15)

    def test_longer_filter_is_sharper_but_not_deeper(self):
        depth, width = {}, {}
        for order in (200, 800):
            f = np.linspace(40, 170, 80001)
            values = gain("fir", f, band="lowpass", high_hz=40.0, order=order)
            level = 20 * np.log10(values + 1e-300)
            width[order] = f[level > -50][-1] - 40
            depth[order] = level[f > 40 + 4 * FS / order].max()
        assert width[200] / width[800] == pytest.approx(4, rel=0.05)
        assert depth[800] == pytest.approx(depth[200], abs=2)


class TestModes:
    @pytest.mark.parametrize("name", [*IIR, "notch", "fir"])
    def test_label_matches_behaviour(self, name, rng):
        x = rng.standard_normal(4000)
        causal = algorithm(name).process(x, FS, {"mode": "causal"})
        offline = algorithm(name).process(x, FS, {"mode": "zero_phase"})
        assert causal.processing_class == "causal"
        assert offline.processing_class == "offline_zero_phase"
        assert not np.allclose(causal.output, offline.output)
        changed = x.copy()
        changed[3000:] += 1
        again = algorithm(name).process(changed, FS, {"mode": "causal"}).output
        assert again[:3000] == pytest.approx(causal.output[:3000], abs=1e-10)

    @pytest.mark.parametrize("name", [*IIR, "notch"])
    @pytest.mark.parametrize("mode", ["causal", "zero_phase"])
    def test_a_constant_start_gives_no_transient(self, name, mode):
        """Both initialisations continue the signal, so a constant is only scaled."""
        y = algorithm(name).process(np.full(3000, 0.7), FS, {"mode": mode}).output
        assert np.ptp(y) < 1e-6

    @pytest.mark.parametrize("name", ["butterworth", "bessel", "notch"])
    def test_odd_extension_continues_a_slope(self, name):
        """A ramp has no noise. Padding with a constant would bend it at both ends."""
        ramp = np.linspace(-1, 2, 4000)
        params = {} if name == "notch" else {"band": "lowpass"}
        y = algorithm(name).process(ramp, FS, params).output
        assert np.abs(y - ramp).max() < 1e-6

    @pytest.mark.parametrize("name", IIR)
    def test_group_delay_shifts_a_slow_envelope(self, name):
        """A narrow tone burst arrives later by exactly the group delay at its frequency."""
        t = np.arange(14400) / FS
        envelope = np.exp(-((t - 20) ** 2) / (2 * 2.0**2))
        params = {"mode": "causal", "band": "lowpass", "high_hz": 40.0}
        if name == "chebyshev2":
            params["high_hz"] = 60.0
        y = algorithm(name).process(envelope * np.sin(2 * np.pi * 20 * t), FS, params).output
        centre = np.sum(t * y**2) / np.sum(y**2)
        delay = algorithm(name).group_delay(params, FS, np.array([20.0]))[0] / FS
        assert centre - 20 == pytest.approx(delay, abs=2e-4)


class TestNumericalLimits:
    @pytest.mark.parametrize("name", IIR)
    @pytest.mark.parametrize("band", BANDS)
    def test_order_twelve_stays_stable_or_is_refused(self, name, band, rng):
        params, _ = BANDS[band]
        x = rng.standard_normal(20000)
        for mode in ("causal", "zero_phase"):
            y = algorithm(name).process(x, FS, {"band": band, "order": 12, "mode": mode} | params)
            assert np.isfinite(y.output).all()
            assert np.std(y.output[5000:15000]) < 1.05

    @pytest.mark.parametrize("name", IIR)
    def test_extreme_cutoff_never_returns_nonsense(self, name, rng):
        x = rng.standard_normal(5000)
        params = {"band": "bandpass", "low_hz": 1e-4, "high_hz": 100.0, "order": 12}
        try:
            result = algorithm(name).process(x, 1000.0, params)
        except NumericalInstabilityError:
            return
        assert np.isfinite(result.output).all()
        assert any("settle" in text for text in result.warnings)

    @pytest.mark.parametrize("name", [*IIR, "fir", "notch"])
    def test_very_low_sampling_frequency(self, name, rng):
        """At 10 Hz the default cutoffs lie above Nyquist and are refused, valid ones work."""
        x = rng.standard_normal(500)
        with pytest.raises(InvalidParameterError, match="Nyquist"):
            algorithm(name).process(x, 10.0)
        fitting = {"frequency_hz": 3.0} if name == "notch" else {"low_hz": 0.5, "high_hz": 4.0}
        extra = {"order": 100} if name == "fir" else {}
        assert np.isfinite(algorithm(name).process(x, 10.0, fitting | extra).output).all()

    @pytest.mark.parametrize("name", [*IIR, "notch", "fir"])
    @pytest.mark.parametrize("mode", ["causal", "zero_phase"])
    def test_short_recordings_warn(self, name, mode):
        x = np.sin(np.arange(60) / 5)
        result = algorithm(name).process(x, FS, {"mode": mode})
        assert result.output.shape == x.shape
        assert np.isfinite(result.output).all()
        if name != "notch" or result.transient_samples >= x.size:
            assert result.warnings

    @pytest.mark.parametrize(("name", "params"), [
        ("chebyshev1", {"passband_ripple_db": 0.0}), ("chebyshev1", {"passband_ripple_db": -1.0}),
        ("chebyshev1", {"passband_ripple_db": 7.0}),
        ("chebyshev2", {"stopband_attenuation_db": 5.0}),
        ("elliptic", {"passband_ripple_db": float("nan")}),
        ("elliptic", {"stopband_attenuation_db": float("inf")}),
        ("bessel", {"normalisation": "delay"}), ("bessel", {"order": 0}),
        ("butterworth", {"order": 13}), ("butterworth", {"order": 2.5}),
        ("butterworth", {"low_hz": 40.0, "high_hz": 40.0}),
        ("butterworth", {"high_hz": 180.0}), ("chebyshev2", {"high_hz": 200.0}),
        ("notch", {"quality": 0.0}), ("notch", {"quality": -3.0}),
        ("notch", {"frequency_hz": 180.0}), ("fir", {"order": 101}),
        ("fir", {"window": "boxcar"}), ("elliptic", {"mode": "both"}),
    ])
    def test_invalid_parameters(self, name, params):
        with pytest.raises(InvalidParameterError):
            algorithm(name).process(np.ones(2000), FS, params)


@pytest.mark.parametrize(("design", "name"), [
    ("cheby1", "chebyshev1"), ("cheby2", "chebyshev2"), ("elliptic", "elliptic"),
    ("bessel", "bessel")])
@pytest.mark.parametrize("mode", ["causal", "zero_phase"])
def test_combined_component_of_phase_two_is_unchanged(ecg, design, name, mode):
    """Old experiments use ``iir``. Its defaults must keep giving the same numbers."""
    old = algorithm("iir").process(ecg.channel(0), ecg.fs, {"design": design, "mode": mode})
    options = {"low_hz": 0.5, "high_hz": 40.0, "order": 4, "mode": mode}
    options |= {"passband_ripple_db": 0.5} if design in ("cheby1", "elliptic") else {}
    options |= {"normalisation": "phase"} if design == "bessel" else {}
    new = algorithm(name).process(ecg.channel(0), ecg.fs, options)
    assert np.array_equal(old.output, new.output)
    assert algorithm("iir").superseded_by
