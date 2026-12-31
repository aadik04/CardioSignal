"""Clean signal, noise and noisy signal: their sum, their level and their separate storage."""

from dataclasses import replace

import numpy as np
import pytest

from research_engine.core import (
    GroundTruth,
    InvalidParameterError,
    InvalidSignalError,
    NumericalInstabilityError,
    Recording,
)
from research_engine.data import generate_ecg
from research_engine.evaluation import EvaluationConfig
from research_engine.experiments import (
    RecordingSelection,
    build_condition,
    evaluate_signal,
    noisy_recording,
)
from research_engine.noise_models import NOISE_MODELS, NoiseConfig, inject_noise

FS = 360.0
SQUARE = np.tile([1.0, -1.0], 1800)  # variance exactly 1
MIX = {"label": "mix", "target_snr_db": 3,
       "components": [{"type": "baseline_wander"}, {"type": "powerline"}, {"type": "emg"},
                      {"type": "electrode_motion"}, {"type": "gaussian"}]}


def one(kind, **options):
    return NoiseConfig(components=[{"type": kind}], **options)


def amplitude(rms):
    return NoiseConfig(level_mode="amplitude",
                       components=[{"type": "gaussian", "rms_amplitude": rms}])


class TestMixture:
    def test_the_three_signals_belong_together(self, ecg):
        clean = ecg.channel(0)
        before = clean.copy()
        mix = inject_noise(clean, FS, NoiseConfig(**MIX), 5)
        assert np.array_equal(clean, before)
        assert np.array_equal(mix.clean, before)
        assert np.array_equal(mix.clean + mix.noise, mix.noisy)
        assert np.sum(mix.realisation.components, axis=0) == pytest.approx(mix.noise, abs=1e-12)
        assert len(mix.realisation.components) == 5
        for array in (mix.clean, mix.noise, mix.noisy):
            with pytest.raises(ValueError, match="read-only"):
                array[0] = 0.0

    @pytest.mark.parametrize("kind", [k for k in NOISE_MODELS if k != "recorded"])
    @pytest.mark.parametrize("target", [-20, 0, 40])
    def test_achieved_snr_from_the_two_observable_signals(self, ecg, kind, target):
        """The powers are computed here from sums, without the functions under test."""
        mix = inject_noise(ecg.channel(0), FS, one(kind, target_snr_db=target), 2)
        difference = mix.noisy - mix.clean
        n = difference.size
        signal = np.sum(mix.clean**2) / n - (np.sum(mix.clean) / n) ** 2
        noise = np.sum(difference**2) / n - (np.sum(difference) / n) ** 2
        achieved = 10 * np.log10(signal / noise)
        assert achieved == pytest.approx(target, abs=1e-6)
        assert mix.check["measured_db"] == pytest.approx(achieved, abs=1e-6)
        assert mix.check["target_db"] == target

    def test_known_powers_give_the_expected_decibels(self):
        """Power 1 against 0.1^2 is a ratio of 100, which is 20 dB."""
        mix = inject_noise(SQUARE, FS, amplitude(0.1), 1)
        assert mix.check is None
        assert mix.realisation.achieved["power_snr_db"] == pytest.approx(20.0, abs=1e-9)

    def test_an_offset_does_not_count_as_signal_power(self):
        for offset in (0.0, 5.0, -300.0):
            mix = inject_noise(SQUARE + offset, FS, one("gaussian", target_snr_db=10), 1)
            assert np.var(mix.noise) == pytest.approx(0.1, rel=1e-9)

    @pytest.mark.parametrize("level", [0.0, 0.1, -2.0])
    def test_a_constant_signal_has_no_snr(self, level):
        flat = np.full(3600, level)
        with pytest.raises(InvalidSignalError, match="constant"):
            inject_noise(flat, FS, one("gaussian"), 1)
        mix = inject_noise(flat, FS, amplitude(0.1), 1)
        assert np.std(mix.noise) == pytest.approx(0.1)
        assert mix.realisation.achieved["power_snr_db"] is None

    def test_noise_lost_in_rounding_is_refused(self):
        """Doubles near 1e11 are 1.5e-5 apart, so noise of RMS 1e-5 cannot be added to them."""
        with pytest.raises(NumericalInstabilityError, match="too small"):
            inject_noise(SQUARE + 1e11, FS, one("gaussian", target_snr_db=100), 1)

    @pytest.mark.parametrize("bad", [np.array([]), np.array([1.0]), np.array([1.0, np.nan, 2.0])])
    def test_unusable_signals(self, bad):
        with pytest.raises(InvalidSignalError):
            inject_noise(bad, FS, one("gaussian"), 1)

    def test_a_very_short_signal(self):
        mix = inject_noise(np.array([0.0, 1.0, 0.0, 2.0]), FS, one("gaussian", target_snr_db=0), 1)
        assert np.var(mix.noise) == pytest.approx(np.var(mix.clean))


class TestNoisyRecording:
    selection = RecordingSelection(recording_id="ecg", start_s=5, end_s=25)

    def make(self, ecg, seed=4, **changes):
        return noisy_recording(self.selection, NoiseConfig(**MIX | changes), seed,
                               {"ecg": ecg}.__getitem__)

    def test_all_three_signals_are_stored(self, ecg):
        digest = ecg.digest()
        noisy = self.make(ecg)
        truth = noisy.ground_truth
        assert np.array_equal(truth.clean, ecg.signals[1800:9000])
        assert np.array_equal(truth.clean + truth.noise, noisy.signals)
        assert ecg.digest() == digest
        assert noisy.origin == "synthetic"
        assert noisy.start_time_s == 5.0

    def test_the_stored_description_reproduces_it(self, ecg):
        first = self.make(ecg)
        added = first.metadata["added_noise"]
        assert added["source_digest"] == ecg.digest()
        again = noisy_recording(RecordingSelection(**added["selection"]),
                                NoiseConfig(**added["configuration"]), added["seed"],
                                {"ecg": ecg}.__getitem__)
        assert again.digest() == first.digest()
        assert self.make(ecg, seed=5).digest() != first.digest()

    def test_annotations_move_with_the_segment(self, ecg):
        beats = ecg.beat_samples()
        inside = beats[(beats >= 1800) & (beats < 9000)]
        assert self.make(ecg).beat_samples().tolist() == (inside - 1800).tolist()

    @pytest.mark.parametrize(("origin", "kind"), [
        ("synthetic", "synthetic_clean"), ("measured", "original_before_added_noise")])
    def test_it_is_evaluated_against_the_clean_signal(self, ecg, origin, kind):
        """A noisy synthetic recording must never pass for its own clean reference."""
        noisy = self.make(replace(ecg, origin=origin))
        condition = build_condition(RecordingSelection(recording_id="noisy"), None, 1,
                                    {"noisy": noisy}.__getitem__)
        assert condition.reference_kind == kind
        assert np.array_equal(condition.reference, noisy.ground_truth.clean[:, 0])
        report = evaluate_signal(condition, condition.signal, EvaluationConfig(edge_exclusion_s=0))
        assert report.values["snr_db"] == pytest.approx(3.0, abs=1e-6)
        assert condition.noise.achieved["power_snr_db"] == pytest.approx(3.0, abs=1e-6)

    def test_it_equals_the_condition_it_was_made_from(self, ecg):
        direct = build_condition(self.selection, NoiseConfig(**MIX), 4, {"ecg": ecg}.__getitem__)
        assert np.array_equal(self.make(ecg).signals[:, 0], direct.signal)

    def test_further_noise_and_pairing_are_refused(self, ecg):
        provider = {"noisy": self.make(ecg), "ecg": ecg}.__getitem__
        with pytest.raises(InvalidParameterError, match="already contains"):
            build_condition(RecordingSelection(recording_id="noisy"), NoiseConfig(**MIX), 1,
                            provider)
        paired = RecordingSelection(recording_id="noisy", paired_reference_id="ecg")
        with pytest.raises(InvalidParameterError, match="already contains"):
            build_condition(paired, None, 1, provider)


class TestGroundTruth:
    def test_parts_must_add_up_exactly(self):
        clean, noise = np.ones((10, 1)), np.full((10, 1), 0.1)
        Recording("x", clean + noise, 100, ("a",), ("mV",), "measured", "test",
                  ground_truth=GroundTruth(clean, noise))
        with pytest.raises(InvalidSignalError, match="do not add up"):
            Recording("x", clean + 2 * noise, 100, ("a",), ("mV",), "measured", "test",
                      ground_truth=GroundTruth(clean, noise))
        with pytest.raises(InvalidSignalError, match="shape"):
            Recording("x", (clean + noise)[:5], 100, ("a",), ("mV",), "measured", "test",
                      ground_truth=GroundTruth(clean, noise))

    def test_missing_samples_are_refused(self):
        with pytest.raises(InvalidSignalError, match="non-finite"):
            GroundTruth(np.array([[np.nan]]), np.array([[0.0]]))

    def test_it_is_part_of_the_identity(self):
        """The same noisy samples with and without known parts are different data."""
        ecg = generate_ecg({"duration_s": 5})
        zero = GroundTruth(ecg.signals, np.zeros_like(ecg.signals))
        assert replace(ecg, ground_truth=zero).digest() != ecg.digest()
