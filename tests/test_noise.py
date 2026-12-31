from dataclasses import replace

import numpy as np
import pytest
from pydantic import ValidationError

from research_engine.core import (
    Annotations,
    InvalidParameterError,
    Recording,
    UnknownComponentError,
)
from research_engine.evaluation import band_power, power_spectral_density
from research_engine.experiments import build_condition
from research_engine.experiments.config import RecordingSelection
from research_engine.noise_models import NOISE_MODELS, NoiseConfig, generate_noise
from research_engine.noise_models.mixer import snr_db

FS = 360.0
GENERATED = [name for name in NOISE_MODELS if name != "recorded"]


def config(*components, **options):
    return NoiseConfig(components=[c if isinstance(c, dict) else {"type": c} for c in components],
                       **options)


@pytest.mark.parametrize("name", GENERATED)
@pytest.mark.parametrize("target", [-6.0, 0.0, 12.5])
def test_target_snr_is_met_exactly(ecg, name, target):
    clean = ecg.channel(0)
    result = generate_noise(clean, FS, config(name, target_snr_db=target), 3)
    measured = 10 * np.log10(np.var(clean) / np.var(result.noise))
    assert measured == pytest.approx(target, abs=1e-9)
    assert result.achieved["power_snr_db"] == pytest.approx(target, abs=1e-9)


def test_qrs_amplitude_definition(ecg):
    """Unit-peak-to-peak check against the formula of the WFDB nst program."""
    clean, beats = ecg.channel(0), ecg.beat_samples()
    result = generate_noise(
        clean, FS, config("gaussian", target_snr_db=6, snr_definition="qrs_amplitude"), 3,
        beats=beats,
    )
    spans = [np.ptp(clean[b - 18 : b + 19]) for b in beats if 18 <= b < clean.size - 18]
    blocks = result.noise[: 30 * 360].reshape(30, 360).std(axis=1)
    cut = int(0.05 * len(spans))
    signal = np.mean(np.sort(spans)[cut : len(spans) - cut]) ** 2 / 8
    noise = np.mean(np.sort(blocks)[1:-1]) ** 2
    assert 10 * np.log10(signal / noise) == pytest.approx(6.0, abs=1e-9)
    # The two definitions disagree by many decibels, which is why both are always reported.
    assert result.achieved["power_snr_db"] < 0


def test_ventricular_beats_do_not_define_the_signal_level(ecg):
    """``nst`` measures normal QRS complexes only (``sigamp``: ``map1(anntyp) == NORMAL``)."""
    clean, beats = ecg.channel(0), ecg.beat_samples()
    wide = clean.copy()
    ventricular = beats[1::3]
    for beat in ventricular:
        wide[beat - 18 : beat + 19] *= 3
    symbols = tuple("V" if beat in ventricular else "N" for beat in beats)
    recording = replace(ecg, signals=wide[:, None],
                        annotations=Annotations(beats, symbols, "test"))
    noise = {"components": [{"type": "gaussian"}], "target_snr_db": 6,
             "snr_definition": "qrs_amplitude"}
    condition = build_condition(RecordingSelection(recording_id="a"), NoiseConfig(**noise), 1,
                                lambda _: recording)
    normal = np.setdiff1d(beats, ventricular)
    assert condition.beats.size == beats.size  # detection is still judged on every beat
    assert snr_db(wide, condition.noise.noise, FS, "qrs_amplitude", normal) == pytest.approx(6)
    assert snr_db(wide, condition.noise.noise, FS, "qrs_amplitude", beats) > 7


def test_qrs_definition_without_beats_is_refused(ecg):
    with pytest.raises(InvalidParameterError, match="beat annotations"):
        generate_noise(ecg.channel(0), FS, config("gaussian", snr_definition="qrs_amplitude"), 1)


@pytest.mark.parametrize("name", GENERATED)
def test_amplitude_mode_sets_the_rms(ecg, name):
    noise = generate_noise(ecg.channel(0), FS,
                           config({"type": name, "rms_amplitude": 0.07}, level_mode="amplitude"),
                           1).noise
    assert np.sqrt(np.mean(noise**2)) == pytest.approx(0.07)
    assert np.mean(noise) == pytest.approx(0.0, abs=1e-12)


def test_component_weights_are_power_ratios(ecg):
    result = generate_noise(
        ecg.channel(0), FS,
        config({"type": "gaussian", "weight": 4.0}, {"type": "powerline", "weight": 1.0}), 1,
    )
    first, second = result.components
    assert np.var(first) / np.var(second) == pytest.approx(4.0)
    assert first + second == pytest.approx(result.noise)


@pytest.mark.parametrize("name", GENERATED)
def test_seed_reproduces_and_varies(ecg, name):
    clean = ecg.channel(0)
    a, b, c = (generate_noise(clean, FS, config(name), seed).noise for seed in (5, 5, 6))
    assert np.array_equal(a, b)
    assert not np.allclose(a, c)


def test_streams_are_independent_of_later_components(ecg):
    clean = ecg.channel(0)
    alone = generate_noise(clean, FS, config("gaussian", level_mode="amplitude"), 9)
    mixed = generate_noise(clean, FS, config("gaussian", "emg", level_mode="amplitude"), 9)
    assert np.array_equal(alone.components[0], mixed.components[0])


def test_same_seed_scales_one_realisation_across_snr(ecg):
    clean = ecg.channel(0)
    strong, weak = (generate_noise(clean, FS, config("emg", target_snr_db=s), 2).noise
                    for s in (0.0, 20.0))
    assert strong == pytest.approx(10 * weak)


def test_onset_and_duration(ecg):
    result = generate_noise(
        ecg.channel(0), FS, config({"type": "gaussian", "onset_s": 5, "duration_s": 10}), 1
    )
    assert not result.noise[:1800].any()
    assert not result.noise[5400:].any()
    assert result.active.sum() == 3600


def test_active_scope_measures_snr_where_noise_is_present(ecg):
    clean = ecg.channel(0)
    result = generate_noise(clean, FS, config({"type": "gaussian", "onset_s": 5, "duration_s": 10},
                                              snr_scope="active", target_snr_db=6), 1)
    part = slice(1800, 5400)
    assert 10 * np.log10(np.var(clean[part]) / np.var(result.noise[part])) == pytest.approx(6)


def test_clean_signal_is_not_modified(ecg):
    clean = ecg.channel(0)
    before = clean.copy()
    generate_noise(clean, FS, config(*GENERATED), 1)
    assert np.array_equal(clean, before)


class TestSpectra:
    clean = np.sin(np.arange(360 * 300) / 50)

    def fraction(self, component, low, high):
        noise = generate_noise(self.clean, FS, config(component), 4).noise
        psd = power_spectral_density(noise, FS, segment_s=30)
        return band_power(psd, low, high) / band_power(psd, 0, 181)

    def test_baseline_wander_is_confined(self):
        assert self.fraction("baseline_wander", 0, 0.6) > 0.999

    def test_emg_is_confined(self):
        assert self.fraction({"type": "emg", "parameters": {"low_hz": 30, "high_hz": 100}},
                             25, 110) > 0.99

    def test_gaussian_is_flat(self):
        assert self.fraction("gaussian", 0, 90) == pytest.approx(0.5, abs=0.01)

    def test_powerline_harmonics(self):
        item = {"type": "powerline",
                "parameters": {"frequency_hz": 50, "n_harmonics": 3, "harmonic_decay": 0.5}}
        noise = generate_noise(self.clean, FS, config(item), 4).noise
        psd = power_spectral_density(noise, FS)
        powers = [band_power(psd, f - 1, f + 1) for f in (50, 100, 150)]
        assert powers[1] / powers[0] == pytest.approx(0.25, rel=0.01)
        assert powers[2] / powers[1] == pytest.approx(0.25, rel=0.01)

    def test_pure_drift_has_the_requested_frequency(self):
        item = {"type": "baseline_wander",
                "parameters": {"low_hz": 0.2, "high_hz": 0.2, "n_sinusoids": 1}}
        noise = generate_noise(self.clean, FS, config(item, level_mode="amplitude"), 4).noise
        spectrum = np.abs(np.fft.rfft(noise))
        assert np.argmax(spectrum) / 300 == pytest.approx(0.2)
        assert np.max(noise) == pytest.approx(0.1 * np.sqrt(2), rel=1e-3)


class TestWaveforms:
    """Each model on its own, against properties that follow from its definition."""

    def raw(self, name, seconds, seed=1, fs=FS, **parameters):
        model = NOISE_MODELS[name]
        rng = np.random.default_rng(seed)
        return model.generate(round(seconds * fs), fs, model.resolve(parameters), rng)

    def test_sinusoidal_drift_is_one_sinusoid(self):
        x, _ = self.raw("baseline_wander", 20, shape="sinusoid", frequency_hz=0.3)
        t = np.arange(x.size) / FS
        basis = np.column_stack([np.cos(2 * np.pi * 0.3 * t), np.sin(2 * np.pi * 0.3 * t)])
        weights, *_ = np.linalg.lstsq(basis, x)
        assert np.max(np.abs(x - basis @ weights)) < 1e-12
        assert np.hypot(*weights) == pytest.approx(1.0)

    def test_random_walk_falls_with_the_square_of_frequency(self):
        """Its PSD is proportional to 1/f^2 below the cutoff, a slope of -2 in log-log axes."""
        spectra = []
        for seed in range(20):
            x, _ = self.raw("baseline_wander", 300, seed, shape="random_walk", high_hz=2.0)
            spectra.append(power_spectral_density(x, FS, segment_s=60).values)
        f = power_spectral_density(x, FS, segment_s=60).frequencies
        mean = np.mean(spectra, axis=0)
        band = (f >= 0.1) & (f <= 1.0)
        assert np.polyfit(np.log(f[band]), np.log(mean[band]), 1)[0] == pytest.approx(-2, abs=0.15)
        assert mean[f > 4].sum() < 1e-4 * mean[(f > 0.05)].sum()

    @pytest.mark.parametrize("fs", [250.0, 360.0, 1000.0])
    @pytest.mark.parametrize("mains", [50.0, 60.0])
    def test_mains_frequency_does_not_depend_on_the_sampling_rate(self, fs, mains):
        x, _ = self.raw("powerline", 10, fs=fs, frequency_hz=mains)
        assert np.argmax(np.abs(np.fft.rfft(x))) * fs / x.size == pytest.approx(mains, abs=0.051)

    def test_emg_is_stochastic_and_zero_mean(self):
        first, second = (self.raw("emg", 60, seed)[0] for seed in (1, 2))
        assert abs(np.corrcoef(first, second)[0, 1]) < 0.05
        assert abs(first.mean()) < 0.01 * first.std()

    @staticmethod
    def decay_ms(x):
        """Time constant from the tail of a single event, where only the slow part is left."""
        peak = int(np.argmax(np.abs(x)))
        tail = np.abs(x[peak:])
        keep = np.flatnonzero((tail < 0.3 * tail[0]) & (tail > 1e-3 * tail[0]))
        return -1000 / FS / np.polyfit(keep, np.log(tail[keep]), 1)[0]

    def single_events(self, **parameters):
        found = []
        for seed in range(60):
            x, info = self.raw("electrode_motion", 20, seed, events_per_minute=1, rise_ms=10,
                               decay_ms=300, **parameters)
            if info["n_events"] == 1 and np.argmax(np.abs(x)) < x.size - 5 * FS:
                found.append((self.decay_ms(x), info["decay_ms_range"][0]))
        assert len(found) > 15
        return np.array(found)

    def test_motion_events_last_as_long_as_reported(self):
        fitted, reported = self.single_events(duration_spread=0.4).T
        assert fitted == pytest.approx(reported, rel=0.02)
        assert np.std(np.log(fitted)) == pytest.approx(0.4, abs=0.15)

    def test_motion_events_without_spread_are_equally_long(self):
        assert self.single_events(duration_spread=0)[:, 0] == pytest.approx(300, rel=0.02)

    def test_motion_events_follow_the_requested_rate(self):
        counts = [self.raw("electrode_motion", 60, seed, events_per_minute=12)[1]["n_events"]
                  for seed in range(200)]
        # The mean of 200 Poisson counts has a standard error of sqrt(12 / 200) = 0.24.
        assert np.mean(counts) == pytest.approx(12, abs=1)
        assert np.var(counts) == pytest.approx(12, rel=0.35)

    def test_gaussian_samples_are_normal_and_uncorrelated(self):
        x, _ = self.raw("gaussian", 300)
        z = (x - x.mean()) / x.std()
        assert np.mean(z**3) == pytest.approx(0, abs=0.03)
        assert np.mean(z**4) == pytest.approx(3, abs=0.06)
        assert np.mean(np.abs(z) > 1.959964) == pytest.approx(0.05, abs=0.003)
        assert abs(np.mean(z[1:] * z[:-1])) < 0.015


class TestRefusals:
    @pytest.mark.parametrize(("name", "parameters"), [
        ("baseline_wander", {"low_hz": 0.6, "high_hz": 0.5}),
        ("baseline_wander", {"shape": "sinusoid", "frequency_hz": 0}),
        ("baseline_wander", {"shape": "square"}),
        ("powerline", {"frequency_hz": -50}),
        ("electrode_motion", {"decay_ms": 0}),
        ("electrode_motion", {"duration_spread": -0.1}),
        ("gaussian", {"sigma": 1}),
        ("emg", {"low_hz": float("nan")}),
    ])
    def test_invalid_model_parameters(self, ecg, name, parameters):
        with pytest.raises(InvalidParameterError):
            generate_noise(ecg.channel(0), FS, config({"type": name, "parameters": parameters}), 1)

    def test_aliased_harmonic(self, ecg):
        item = {"type": "powerline", "parameters": {"frequency_hz": 60, "n_harmonics": 3}}
        with pytest.raises(InvalidParameterError, match="alias"):
            generate_noise(ecg.channel(0), FS, config(item), 1)

    def test_onset_outside_segment(self, ecg):
        with pytest.raises(InvalidParameterError, match="outside"):
            generate_noise(ecg.channel(0), FS, config({"type": "emg", "onset_s": 31}), 1)

    def test_unknown_model(self, ecg):
        with pytest.raises(UnknownComponentError):
            generate_noise(ecg.channel(0), FS, config("pink"), 1)

    @pytest.mark.parametrize("seed", [-1, 1.0, True, 2**32])
    def test_bad_seed(self, ecg, seed):
        with pytest.raises(InvalidParameterError):
            generate_noise(ecg.channel(0), FS, config("gaussian"), seed)

    def test_bad_configuration(self):
        for bad in ({"components": []}, {"components": [{"type": "emg", "weight": 0}]},
                    {"components": [{"type": "emg"}], "target_snr_db": None},
                    {"components": [{"type": "emg", "colour": "red"}]}):
            with pytest.raises(ValidationError):
                NoiseConfig(**bad)


class TestRecordedNoise:
    def recording(self, fs=360.0, seconds=60):
        values = np.random.default_rng(1).standard_normal((round(fs * seconds), 1))
        return Recording("em", values, fs, ("noise1",), ("mV",), "measured", "wfdb")

    def run(self, clean, source, **params):
        item = {"type": "recorded", "parameters": {"recording_id": "n", **params}}
        return generate_noise(clean, FS, config(item, level_mode="amplitude"), 1,
                              resolver=lambda _: source)

    def test_uses_the_recorded_samples(self, ecg):
        source = self.recording()
        noise = self.run(ecg.channel(0), source, offset_s=10).noise
        expected = source.channel(0)[3600 : 3600 + noise.size]
        assert np.corrcoef(noise, expected)[0, 1] == pytest.approx(1.0)

    def test_random_offset_is_reported(self, ecg):
        details = self.run(ecg.channel(0), self.recording()).details[0]
        assert 0 <= details["parameters"]["offset_s"] <= 30

    def test_different_rate_is_resampled(self, ecg):
        details = self.run(ecg.channel(0), self.recording(fs=250.0), offset_s=0).details[0]
        assert details["parameters"]["resampled"]

    def test_noise_is_never_looped(self, ecg):
        with pytest.raises(InvalidParameterError, match="never looped"):
            self.run(ecg.channel(0), self.recording(seconds=10))
