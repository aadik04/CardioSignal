import numpy as np
import pytest
from scipy import signal as sps

from research_engine.core import InvalidParameterError
from research_engine.evaluation import (
    amplitude_spectrum,
    band_power,
    mean_coherence,
    power_spectral_density,
    spectrogram,
)

FS = 360.0
T = np.arange(3600) / FS


@pytest.mark.parametrize("window", ["boxcar", "hann", "blackman"])
@pytest.mark.parametrize(("frequency", "amplitude"), [(5.0, 1.0), (60.0, 0.25), (120.0, 3.0)])
def test_on_bin_sinusoid_reads_its_amplitude(window, frequency, amplitude):
    spectrum = amplitude_spectrum(amplitude * np.sin(2 * np.pi * frequency * T + 0.4), FS, window)
    peak = int(np.argmax(spectrum.values))
    assert spectrum.frequencies[peak] == pytest.approx(frequency)
    assert spectrum.values[peak] == pytest.approx(amplitude, rel=1e-3)


def test_components_are_resolved_and_offset_removed():
    x = 7.0 + np.sin(2 * np.pi * 10 * T) + 0.5 * np.sin(2 * np.pi * 50 * T)
    spectrum = amplitude_spectrum(x, FS, "boxcar")
    assert spectrum.values[100] == pytest.approx(1.0)
    assert spectrum.values[500] == pytest.approx(0.5)
    others = np.delete(spectrum.values, [100, 500])
    assert others.max() < 1e-12


def test_nyquist_bin_is_not_doubled():
    x = np.cos(np.pi * np.arange(100))  # alternates +1, -1: amplitude 1 at Nyquist
    assert amplitude_spectrum(x, 100.0, "boxcar").values[-1] == pytest.approx(1.0)


@pytest.mark.parametrize("amplitude", [0.1, 2.0])
def test_psd_integrates_to_sinusoid_power(amplitude):
    psd = power_spectral_density(amplitude * np.sin(2 * np.pi * 25 * T), FS)
    assert band_power(psd, 20, 30) == pytest.approx(amplitude**2 / 2, rel=1e-3)


def test_white_noise_psd_level(rng):
    sigma = 0.3
    x = sigma * rng.standard_normal(360 * 600)
    psd = power_spectral_density(x, FS)
    inner = psd.values[5:-5]
    assert np.mean(inner) == pytest.approx(2 * sigma**2 / FS, rel=0.02)


def test_welch_segment_is_reported_when_shortened():
    assert power_spectral_density(T[:500], FS, segment_s=10).settings["segment_samples"] == 500


def test_spectrogram_agrees_with_independent_scipy_function(rng):
    x = rng.standard_normal(3600)
    ours = spectrogram(x, FS, segment_s=0.5, overlap=0.75)
    f, t, values = sps.spectrogram(x, FS, window=sps.get_window("hann", 180), nperseg=180,
                                   noverlap=135, detrend="constant")
    assert ours.times == pytest.approx(t)
    assert ours.frequencies == pytest.approx(f)
    assert ours.values == pytest.approx(values, rel=1e-9)


def test_coherence_limits(rng):
    x = rng.standard_normal(36000)
    assert mean_coherence(x, 3 * x, FS, 1, 40) == pytest.approx(1.0)
    assert mean_coherence(x, rng.standard_normal(36000), FS, 1, 40) < 0.1
    assert mean_coherence(x[:800], x[:800], FS, 1, 40) is None  # one average proves nothing


def test_spectrogram_shows_when_each_frequency_occurs():
    """20 Hz for five seconds, then 90 Hz. Shape and axes follow from the settings."""
    x = np.where(T < 5, np.sin(2 * np.pi * 20 * T), 0.5 * np.sin(2 * np.pi * 90 * T))
    gram = spectrogram(x, FS, segment_s=0.5, overlap=0.75)  # windows of 180 samples, 45 apart
    assert gram.values.shape == (180 // 2 + 1, (3600 - 180) // 45 + 1)
    assert gram.frequencies[0] == 0
    assert gram.frequencies[-1] == FS / 2
    assert gram.times[0] == pytest.approx(0.25, abs=1 / FS)  # centre of the first window
    assert np.diff(gram.times) == pytest.approx(45 / FS)
    ridge = gram.frequencies[np.argmax(gram.values, axis=0)]
    assert np.all(ridge[gram.times < 4.7] == 20)
    assert np.all(ridge[gram.times > 5.3] == 90)
    # A PSD integrates to the power of the sinusoid, A^2 / 2, in every column.
    power = gram.values.sum(axis=0) * FS / 180
    assert power[gram.times < 4.7] == pytest.approx(0.5, rel=1e-3)
    assert power[gram.times > 5.3] == pytest.approx(0.125, rel=1e-3)


def test_a_wrong_sampling_frequency_scales_every_frequency():
    """Why the rate is never guessed: 50 Hz recorded at 360 Hz reads as 34.7 Hz at 250 Hz."""
    spectrum = amplitude_spectrum(np.sin(2 * np.pi * 50 * T), 250.0)
    peak = spectrum.frequencies[np.argmax(spectrum.values)]
    assert peak == pytest.approx(50 * 250 / 360, abs=0.05)


def test_spectra_of_a_zero_signal_are_zero():
    zero = np.zeros(1000)
    for result in (amplitude_spectrum(zero, FS), power_spectral_density(zero, FS),
                   spectrogram(zero, FS)):
        assert np.all(result.values == 0)


def test_spectra_of_a_very_short_signal():
    x = np.sin(2 * np.pi * 90 * T[:16])
    assert amplitude_spectrum(x, FS).frequencies[-1] == FS / 2
    assert np.isfinite(power_spectral_density(x, FS).values).all()
    with pytest.raises(InvalidParameterError, match="longer than the segment"):
        spectrogram(x, FS)
