"""Segments, rules and the quality-aware strategy."""

import numpy as np
import pytest

from research_engine.core import ALGORITHMS, InvalidParameterError
from research_engine.data import generate_ecg
from research_engine.quality_aware.rules import Condition, Rule, decide
from research_engine.quality_aware.segments import segment_signal

FS = 360.0


@pytest.fixture(scope="module")
def clean():
    return generate_ecg({"duration_s": 60.0, "seed": 3}).channel(0)


def run(x, reference=None, fs=FS, **params):
    return ALGORITHMS.get("quality_aware").process(x, fs, params, reference)


def tone(n, frequency, amplitude=1.0):
    return amplitude * np.sin(2 * np.pi * frequency * np.arange(n) / FS)


def actions(result):
    return [item["actions"] for item in result.diagnostics["decisions"]["segments"]]


class TestSegments:
    @pytest.mark.parametrize(("n", "length", "overlap"), [
        (1000, 100, 10), (1001, 100, 50), (999, 100, 0), (100, 100, 20), (37, 100, 20),
        (21600, 2880, 720), (12345, 2880, 1)])
    def test_weights_cover_every_sample_exactly_once(self, n, length, overlap):
        segments = segment_signal(n, length, overlap)
        assert segments.bounds[0][0] == 0
        assert segments.bounds[-1][1] == n
        total = np.zeros(n)
        for index, (start, stop) in enumerate(segments.bounds):
            assert stop - start >= min(n, length)
            total[start:stop] += segments.weight(index)
        np.testing.assert_allclose(total, 1.0, atol=1e-12)
        for (_, stop), (start, _) in zip(segments.bounds, segments.bounds[1:], strict=False):
            assert stop - start == overlap

    def test_excessive_overlap_is_refused(self):
        with pytest.raises(ValueError, match="half"):
            segment_signal(1000, 100, 51)

    def test_a_switched_correction_has_a_bounded_slope(self):
        segments = segment_signal(2000, 200, 50)
        x = np.zeros(2000)
        active = [index % 3 == 1 for index in range(len(segments.bounds))]
        y = segments.join(x, active, lambda j: np.full(np.diff(segments.bounds[j])[0], 3.0))
        assert y.max() == 3.0
        assert np.abs(np.diff(y)).max() <= np.pi / (2 * 50) * 3.0
        np.testing.assert_allclose(y, 3.0 * segments.gate(active))

    def test_equal_treatment_leaves_no_trace_of_the_segments(self, rng):
        x, processed = rng.standard_normal(2000), rng.standard_normal(2000)
        segments = segment_signal(2000, 200, 60)
        y = segments.join(x, [True] * len(segments.bounds),
                          lambda j: processed[slice(*segments.bounds[j])])
        np.testing.assert_allclose(y, processed, atol=1e-13)


class TestRules:
    RULES = (
        Rule("flat", "Missing", (Condition("flat_fraction", 0.1),), None, "withheld.", "withhold"),
        Rule("mains", "Line", (Condition("mains_excess_db", 10), Condition("mains_ratio", 0.01)),
             "notch", "notch filter"),
        Rule("step", "Jump", (Condition("step_ratio", 1.0),), None, "reported only."),
    )
    QUIET = {"flat_fraction": 0.0, "mains_excess_db": 0.0, "mains_ratio": 0.0, "step_ratio": 0.0}

    def decide(self, **values):
        return decide(self.QUIET | values, self.RULES)

    def test_nothing_found(self):
        decision = self.decide()
        assert decision.actions == decision.findings == ()
        assert "left as it is" in decision.reasons[0]

    def test_every_condition_must_hold_and_a_limit_is_not_exceeded_by_itself(self):
        assert self.decide(mains_excess_db=20).actions == ()
        assert self.decide(mains_excess_db=20, mains_ratio=0.01).actions == ()
        assert self.decide(mains_excess_db=20, mains_ratio=0.02).actions == ("notch",)

    def test_the_reason_names_value_and_limit(self):
        text = self.decide(mains_excess_db=20.5, mains_ratio=0.02).reasons[0]
        assert "20.5 dB > 10 dB" in text
        assert "0.02 > 0.01" in text
        assert "notch filter" in text

    def test_report_only(self):
        decision = self.decide(step_ratio=2)
        assert decision.findings == ("step",)
        assert decision.actions == ()

    def test_a_withheld_segment_is_not_processed(self):
        decision = self.decide(flat_fraction=0.5, mains_excess_db=20, mains_ratio=0.02)
        assert decision.findings == ("flat", "mains")
        assert decision.actions == ()
        assert "withheld" in decision.reasons[1]

    def test_a_missing_indicator_leaves_the_rule_undecided(self):
        decision = self.decide(mains_excess_db=None, mains_ratio=0.02)
        assert decision.undecided == ("mains",)
        assert decision.actions == ()
        # A condition that fails settles the matter without the missing one.
        assert self.decide(mains_excess_db=None).undecided == ()


class TestStrategy:
    def test_a_clean_signal_is_returned_unchanged(self, clean):
        result = run(clean)
        assert np.array_equal(result.output, clean)
        assert result.diagnostics["segments_processed"] == 0
        assert result.processing_class == "offline_block"

    @pytest.mark.parametrize(("noise", "action"), [
        (lambda n, rng: tone(n, 60, 0.2), "notch"),
        (lambda n, rng: tone(n, 0.1, 1.0), "highpass"),
        (lambda n, rng: 0.1 * rng.standard_normal(n), "lowpass"),
    ])
    def test_each_noise_calls_for_its_own_step_and_gets_weaker(self, clean, rng, noise, action):
        added = noise(clean.size, rng)
        result = run(clean + added)
        assert set(map(tuple, actions(result))) == {(action,)}
        inner = slice(720, -720)
        error = (result.output - clean)[inner]
        assert np.std(error) < 0.6 * np.std(added[inner])

    def test_only_the_noisy_part_is_processed(self, clean):
        noisy = clean.copy()
        noisy[10800:] += tone(10800, 60, 0.2)
        result = run(noisy)
        done = actions(result)
        assert done[0] == []
        assert done[-1] == ["notch"]
        assert result.diagnostics["changes_of_treatment"] == 1
        first = next(item for item in result.diagnostics["decisions"]["segments"]
                     if item["actions"])
        untouched = round(first["start_s"] * FS)
        assert np.array_equal(result.output[:untouched], noisy[:untouched])
        assert np.sqrt(np.mean((result.output - clean)[14400:-720] ** 2)) < 0.01

    def test_switching_adds_no_jump(self, clean):
        """A drift correction that begins in the middle must not appear as a step."""
        drift = tone(clean.size, 0.1, 1.0) * (np.arange(clean.size) >= 10800)
        noisy = clean + 0.7 + drift
        result = run(noisy)
        assert result.diagnostics["changes_of_treatment"] == 1
        correction = result.output - noisy
        # Slope of the drift itself, plus the documented bound for the fade over 2 s.
        limit = 2 * np.pi * 0.1 / FS + np.pi / (2 * 720) * np.abs(correction).max()
        assert np.abs(np.diff(correction)).max() < 1.5 * limit
        assert np.median(result.output) == pytest.approx(np.median(clean) + 0.7, abs=0.05)

    def test_always_equals_the_plain_chain(self, clean, rng):
        """The control applies the registered filters without any decision."""
        noisy = clean + tone(clean.size, 60, 0.1) + 0.05 * rng.standard_normal(clean.size)
        result = run(noisy, decision="always")
        x = noisy
        for name, params in (
            ("notch", {"frequency_hz": 60, "quality": 30}),
            ("butterworth", {"band": "highpass", "low_hz": 0.5, "order": 2}),
            ("butterworth", {"band": "lowpass", "high_hz": 40, "order": 4})):
            x = ALGORITHMS.get(name).process(x, FS, {"mode": "zero_phase", **params}).output
        difference = result.output - x
        np.testing.assert_allclose(difference, difference.mean(), atol=1e-9)
        assert result.diagnostics["changes_of_treatment"] == 0

    def test_report_only_never_changes_the_signal(self, clean, rng):
        noisy = clean + tone(clean.size, 60, 0.2) + 0.05 * rng.standard_normal(clean.size)
        result = run(noisy, mains_action="report", drift_action="report",
                     broadband_action="report")
        assert np.array_equal(result.output, noisy)
        found = result.diagnostics["decisions"]["segments"][0]
        assert {"mains", "broadband"} <= set(found["findings"])

    def test_electrode_motion_is_reported_but_not_processed(self, clean):
        noisy = clean + 1.5 * (np.arange(clean.size) >= 10900)
        result = run(noisy, drift_action="report")
        findings = {name for item in result.diagnostics["decisions"]["segments"]
                    for name in item["findings"]}
        assert "step" in findings
        assert np.array_equal(result.output, noisy)

    def test_missing_and_saturated_segments_are_withheld(self, clean, rng):
        flat = clean + 0.2 * rng.standard_normal(clean.size)
        flat[7000:10000] = flat[7000]
        clipped = np.clip(3 * clean + 0.2 * rng.standard_normal(clean.size), -0.4, 0.4)
        for signal, rule in ((flat, "flat"), (clipped, "clipped")):
            result = run(signal)
            withheld = [item for item in result.diagnostics["decisions"]["segments"]
                        if rule in item["findings"]]
            assert withheld
            assert all(item["actions"] == [] for item in withheld)
        assert np.array_equal(run(clipped).output, clipped)

    @pytest.mark.parametrize("options", [
        {"broadband_action": "wavelet"}, {"mains_action": "canceller"}])
    def test_alternative_steps_reduce_their_noise(self, clean, rng, options):
        added = (0.1 * rng.standard_normal(clean.size) if "broadband_action" in options
                 else tone(clean.size, 60, 0.2))
        result = run(clean + added, **options)
        assert all(actions(result))
        assert np.std((result.output - clean)[3600:-720]) < 0.6 * np.std(added)

    def test_repetition_is_bit_identical_and_the_input_stays_unchanged(self, clean, rng):
        noisy = clean + 0.1 * rng.standard_normal(clean.size) + tone(clean.size, 60, 0.1)
        copy = noisy.copy()
        first, second = run(noisy), run(noisy)
        assert np.array_equal(noisy, copy)
        assert np.array_equal(first.output, second.output)
        assert first.diagnostics == second.diagnostics

    def test_the_record_contains_the_evidence(self, clean):
        noisy = clean + tone(clean.size, 60, 0.2)
        record = run(noisy).diagnostics["decisions"]
        segment = record["segments"][0]
        limits = {item["feature"]: item["above"] for rule in record["rules"]
                  for item in rule["conditions"] if rule["id"] == "mains"}
        assert all(segment["before"][name] > limit for name, limit in limits.items())
        assert segment["after"]["mains_ratio"] < limits["mains_ratio"]
        assert segment["change_rms"] == pytest.approx(0.2 / np.sqrt(2), rel=0.1)
        assert "60 Hz" in segment["reasons"][0]
        assert record["reference"]["used"] is False
        assert "No reference" in record["reference"]["reason"]

    def test_short_signals(self, clean):
        result = run(clean[:1800])  # 5 s, shorter than one segment
        assert result.diagnostics["segments"] == 1
        assert any("shorter than one segment" in text for text in result.warnings)
        with pytest.raises(InvalidParameterError, match="less than 4 s"):
            run(clean[:1000])

    @pytest.mark.parametrize(("params", "error"), [
        ({"overlap_s": 5.0}, InvalidParameterError),
        ({"window_s": 1.0}, InvalidParameterError),
        ({"mains_hz": 180.0}, InvalidParameterError),
        ({"mains_hz": 200.0, "mains_action": "canceller"}, InvalidParameterError),
        ({"lowpass_hz": 500.0}, InvalidParameterError),
        ({"mains_limit": 3}, InvalidParameterError),
        ({"decision": "learned"}, InvalidParameterError),
    ])
    def test_invalid_parameters(self, clean, params, error):
        with pytest.raises(error):
            run(clean, **params)

    def test_mains_above_nyquist_stays_undecided(self, clean):
        result = run(clean[::3], fs=120.0, mains_action="report")
        for item in result.diagnostics["decisions"]["segments"]:
            assert item["undecided"] == ["mains"]
            assert "unavailable" in item["reasons"][0]


class TestReferenceInput:
    def noise(self, clean, rng):
        return 0.3 * np.convolve(rng.standard_normal(clean.size), [1, 0.8, 0.5], "same")

    def test_a_valid_reference_is_used(self, clean, rng):
        source = rng.standard_normal(clean.size)
        added = 0.2 * np.convolve(source, [1, 0.8, 0.5])[: clean.size]
        result = run(clean + added, source)
        record = result.diagnostics["decisions"]["reference"]
        assert record["used"] is True
        assert record["examination"]["related"] is True
        assert np.std((result.output - clean)[7200:]) < 0.4 * np.std(added)

    @pytest.mark.parametrize("make", [
        lambda clean, rng: rng.standard_normal(clean.size),
        lambda clean, rng: clean * 0.8,
        lambda clean, rng: np.ones(clean.size),
    ], ids=["unrelated", "contains the ECG", "constant"])
    def test_an_unsuitable_reference_is_refused_with_a_reason(self, clean, rng, make):
        noisy = clean + 0.3 * self.noise(clean, rng)
        result = run(noisy, make(clean, rng))
        record = result.diagnostics["decisions"]["reference"]
        assert record["used"] is False
        assert record["reason"].startswith("Not used")
        assert any("reference input was not used" in text for text in result.warnings)
        assert np.array_equal(result.output, run(noisy).output)
