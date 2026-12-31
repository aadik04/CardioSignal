import numpy as np
import pytest

from research_engine.core import InvalidParameterError
from research_engine.data import generate_ecg


@pytest.mark.parametrize("fs", [250.0, 360.0, 1000.0])
def test_annotations_mark_the_r_peaks(fs):
    recording = generate_ecg({"fs": fs, "duration_s": 60})
    x, half = recording.channel(0), round(0.05 * fs)
    for beat in recording.beat_samples():
        if half <= beat < x.size - half:
            peak = beat - half + int(np.argmax(x[beat - half : beat + half + 1]))
            # At most one sample of rounding plus the small pull of the Q and S waves.
            assert abs(peak - beat) <= max(1, round(0.001 * fs))


def test_heart_rate_and_variability():
    recording = generate_ecg({"heart_rate_bpm": 75, "duration_s": 1200, "rr_std_ms": 40,
                              "rsa_amplitude_ms": 0})
    rr = np.diff(recording.beat_samples()) / recording.fs
    assert np.mean(rr) == pytest.approx(0.8, abs=0.004)
    assert np.std(rr) == pytest.approx(0.040, abs=0.003)


def test_perfectly_regular_rhythm_is_periodic():
    recording = generate_ecg({"heart_rate_bpm": 60, "rr_std_ms": 0, "rsa_amplitude_ms": 0,
                              "duration_s": 20})
    x = recording.channel(0)
    assert x[360:3600] == pytest.approx(x[720:3960], abs=1e-12)


@pytest.mark.parametrize("rate", [60, 90, 120, 180])
@pytest.mark.parametrize("shape", [{}, {"t_offset_ms": 600, "t_width_ms": 150, "p_wave": False}])
def test_a_regular_rhythm_is_periodic_from_the_first_sample(rate, shape):
    """Waves of the beats before and after the recording belong to it, too."""
    x = generate_ecg({"heart_rate_bpm": rate, "rr_std_ms": 0, "rsa_amplitude_ms": 0,
                      "duration_s": 10} | shape).channel(0)
    period = 360 * 60 // rate
    assert x[:-period] == pytest.approx(x[period:], abs=1e-12)


REGULAR = {"fs": 1000, "heart_rate_bpm": 60, "rr_std_ms": 0, "rsa_amplitude_ms": 0,
           "duration_s": 5}
ONLY_R = {"p_amplitude_mv": 0, "q_amplitude_mv": 0, "s_amplitude_mv": 0, "t_amplitude_mv": 0}


@pytest.mark.parametrize(("wave", "amplitude", "offset", "width"), [
    ("p", 0.3, 200, 30), ("p", -0.2, 150, 20), ("t", 0.5, 300, 50), ("t", -0.4, 350, 40)])
def test_p_and_t_waves_have_the_requested_shape(wave, amplitude, offset, width):
    """A Gaussian: the peak at the offset, and exp(-1/2) of it one width away on both sides."""
    recording = generate_ecg(REGULAR | ONLY_R | {
        f"{wave}_amplitude_mv": amplitude, f"{wave}_offset_ms": offset, f"{wave}_width_ms": width})
    x, beat = recording.channel(0), recording.beat_samples()[2]
    centre = beat + (offset if wave == "t" else -offset)
    assert x[centre] == pytest.approx(amplitude, rel=1e-6)
    for side in (-width, width):
        assert x[centre + side] == pytest.approx(amplitude * np.exp(-0.5), rel=1e-6)


def test_t_wave_follows_the_square_root_of_the_interval():
    for rate, interval in ((60, 1.0), (75, 0.8), (120, 0.5)):
        recording = generate_ecg(REGULAR | ONLY_R | {"heart_rate_bpm": rate,
                                                     "t_amplitude_mv": 0.4})
        x, beat = recording.channel(0), recording.beat_samples()[2]
        peak = 100 + int(np.argmax(x[beat + 100 : beat + 400]))
        assert peak == pytest.approx(270 * np.sqrt(interval), abs=1)


def test_qrs_width_factor_scales_the_width():
    def half_width(factor):
        recording = generate_ecg(REGULAR | ONLY_R | {"qrs_width_factor": factor})
        beat = recording.beat_samples()[2]
        window = recording.channel(0)[beat - 200 : beat + 200]
        return int(np.sum(window >= 0.5 * window.max()))

    assert half_width(2.0) == pytest.approx(2 * half_width(1.0), abs=2)


@pytest.mark.parametrize(("params", "message"), [
    ({"fs": 150, "qrs_width_factor": 0.5}, "aliased"),
    ({"p_offset_ms": 60, "p_width_ms": 40}, "P wave would overlap"),
    ({"t_offset_ms": 100, "t_width_ms": 100}, "T wave would overlap"),
])
def test_impossible_shapes_are_refused(params, message):
    with pytest.raises(InvalidParameterError, match=message):
        generate_ecg(params)


def test_accepted_shapes_are_free_of_aliasing():
    """At the lowest accepted rate, the spectrum of one QRS complex has died out at Nyquist."""
    recording = generate_ecg(ONLY_R | {"fs": 150, "duration_s": 10, "rr_std_ms": 0})
    beat = recording.beat_samples()[4]
    spectrum = np.abs(np.fft.rfft(recording.channel(0)[beat - 32 : beat + 32]))
    assert spectrum[-1] < 2e-3 * spectrum.max()


def test_merging_waves_are_pointed_out():
    assert generate_ecg({"heart_rate_bpm": 70}).warnings == ()
    assert "next P wave" in generate_ecg({"heart_rate_bpm": 170}).warnings[0]


def test_seed_controls_the_result():
    first, again, other = (generate_ecg({"seed": s}) for s in (1, 1, 2))
    assert first.digest() == again.digest() != other.digest()


def test_amplitude_scale_is_linear():
    one, two = (generate_ecg({"amplitude_scale": s}).channel(0) for s in (1.0, 2.0))
    assert two == pytest.approx(2 * one)


def test_recording_is_immutable_and_marked_synthetic():
    recording = generate_ecg()
    assert recording.origin == "synthetic"
    assert "Synthetic" in recording.metadata["notice"]
    with pytest.raises(ValueError, match="read-only"):
        recording.signals[0, 0] = 1.0


@pytest.mark.parametrize("params", [{"fs": 100}, {"heart_rate_bpm": 0}, {"typo": 1},
                                    {"duration_s": float("nan")}, {"seed": 1.5}, {"p_wave": 1}])
def test_invalid_parameters(params):
    with pytest.raises(InvalidParameterError):
        generate_ecg(params)
