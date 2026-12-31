from typing import get_args

import numpy as np
import pytest

from research_engine.adaptive import (
    REFERENCE_FACTS,
    ReferenceConfig,
    ReferenceContext,
    build_reference,
    examine_reference,
)
from research_engine.core import (
    ALGORITHMS,
    InvalidParameterError,
    MissingReferenceError,
    NumericalInstabilityError,
)
from research_engine.data import generate_ecg

FS = 360.0
PATH = np.array([0.5, -0.3, 0.2, 0.1])


def run(name, d, u, **params):
    return ALGORITHMS.get(name).process(d, FS, params, u)


@pytest.mark.parametrize(("name", "params"), [
    ("lms", {"length": 4, "step_size": 0.02}),
    ("nlms", {"length": 4, "step_size": 0.5}),
    ("rls", {"length": 4, "forgetting": 1.0}),
])
def test_identifies_a_known_path(rng, name, params):
    u = rng.standard_normal(6000)
    result = run(name, np.convolve(u, PATH)[:6000], u, **params)
    assert result.diagnostics["final_weights"] == pytest.approx(PATH, abs=1e-4)
    assert np.abs(result.output[-500:]).max() < 1e-3


@pytest.mark.parametrize("name", ["lms", "nlms"])
def test_recursion_matches_a_literal_transcription(rng, name):
    """Independent, unoptimised implementation written straight from the equations."""
    u, d = rng.standard_normal(200), rng.standard_normal(200)
    mu, length = 0.05, 5
    w, expected = [0.0] * length, []
    for n in range(200):
        window = [u[n - k] if n >= k else 0.0 for k in range(length)]
        error = d[n] - sum(a * b for a, b in zip(w, window, strict=True))
        expected.append(error)
        step = mu if name == "lms" else mu / (1e-6 + sum(v * v for v in window))
        w = [a + step * error * b for a, b in zip(w, window, strict=True)]
    result = run(name, d, u, length=length, step_size=mu)
    assert result.output == pytest.approx(expected, abs=1e-12)
    assert result.diagnostics["final_weights"] == pytest.approx(w, abs=1e-12)


@pytest.mark.parametrize("forgetting", [1.0, 0.99])
def test_rls_equals_the_batch_least_squares_solution(rng, forgetting):
    """RLS must reproduce the regularised weighted normal equations exactly."""
    n, length, delta = 400, 6, 0.1
    u, d = rng.standard_normal(n), rng.standard_normal(n)
    rows = np.array([[u[i - k] if i >= k else 0.0 for k in range(length)] for i in range(n)])
    weights = forgetting ** np.arange(n - 1, -1, -1)
    normal = rows.T @ (weights[:, None] * rows) + delta * forgetting**n * np.eye(length)
    expected = np.linalg.solve(normal, rows.T @ (weights * d))
    result = run("rls", d, u, length=length, forgetting=forgetting, regularisation=delta)
    assert result.diagnostics["final_weights"] == pytest.approx(expected, abs=1e-9)


def test_nlms_does_not_depend_on_reference_scale(rng):
    u, d = rng.standard_normal(1000), rng.standard_normal(1000)
    small = run("nlms", d, u, regularisation=1e-12).output
    large = run("nlms", d, 1000 * u, regularisation=1e-12).output
    assert large == pytest.approx(small, abs=1e-9)


@pytest.mark.parametrize(("name", "params"), [
    ("lms", {"length": 2, "step_size": 0.01}), ("nlms", {"length": 2, "step_size": 0.02}),
    ("rls", {"length": 2}),
])
def test_cancels_mains_with_unknown_phase(ecg, name, params):
    clean = ecg.channel(0)
    t = np.arange(clean.size) / FS
    noisy = clean + 0.2 * np.sin(2 * np.pi * 60 * t + 1.234)
    result = run(name, noisy, np.sin(2 * np.pi * 60 * t), **params)
    settled = slice(3600, None)
    assert np.std((result.output - clean)[settled]) < 0.1 * np.std((noisy - clean)[settled])
    assert result.traces["interference_estimate"] + result.output == pytest.approx(noisy)


def test_step_size_above_the_stability_limit_is_refused():
    u = np.sin(2 * np.pi * 60 * np.arange(3600) / FS)
    with pytest.raises(InvalidParameterError, match="stability limit"):
        run("lms", u, u, length=8, step_size=1.0)


def test_stability_limit_is_two_over_the_largest_eigenvalue(rng):
    """For a white unit-variance reference lambda_max is close to 1."""
    u = rng.standard_normal(20000)
    with pytest.raises(InvalidParameterError):
        run("lms", u, u, length=1, step_size=2.1)
    assert run("lms", 0.1 * u, u, length=1, step_size=0.1).output.size == 20000


def test_rls_wind_up_is_detected():
    u = np.sin(2 * np.pi * 60 * np.arange(20000) / FS)  # excites only two directions
    with pytest.raises(NumericalInstabilityError, match="wind-up"):
        run("rls", u, u, length=16, forgetting=0.99)


@pytest.mark.parametrize("name", ["lms", "nlms", "rls"])
class TestReferenceIsMandatory:
    def test_missing(self, ecg, name):
        with pytest.raises(MissingReferenceError, match="separate reference input"):
            ALGORITHMS.get(name).process(ecg.channel(0), FS)

    def test_wrong_length(self, ecg, name):
        with pytest.raises(MissingReferenceError, match="samples"):
            ALGORITHMS.get(name).process(ecg.channel(0), FS, {}, np.ones(10))

    def test_all_zero(self, ecg, name):
        with pytest.raises(InvalidParameterError, match="zero everywhere"):
            ALGORITHMS.get(name).process(ecg.channel(0), FS, {}, np.zeros(ecg.n_samples))

    def test_causal(self, rng, name):
        d, u = rng.standard_normal(2000), rng.standard_normal(2000)
        changed = d.copy()
        changed[1000:] += 1.0
        first, second = run(name, d, u), run(name, changed, u)
        assert np.array_equal(first.output[:1000], second.output[:1000])


class TestReferences:
    def context(self, ecg, noise=True, **options):
        x = ecg.channel(0)
        n = np.random.default_rng(0).standard_normal(x.size) if noise else None
        return ReferenceContext(FS, x if n is None else x + n, x if noise else None, n,
                                [] if n is None else [n], **options)

    def test_oracle_sensor_is_labelled(self, ecg):
        context = self.context(ecg)
        result = build_reference(
            ReferenceConfig(kind="simulated_sensor", sensor_noise_ratio=0), context)
        assert result.privileged
        assert "oracle" in result.description
        assert np.array_equal(result.values, context.noise)

    def test_sensor_noise_and_path(self, ecg):
        context = self.context(ecg)
        config = ReferenceConfig(kind="simulated_sensor", path=[0, 2], sensor_noise_ratio=0.5)
        values = build_reference(config, context).values
        ideal = np.convolve(context.noise, [0, 2])[: values.size]
        assert np.std(values - ideal) / np.std(ideal) == pytest.approx(0.5, rel=0.05)

    def test_sensor_without_noise_is_refused(self, ecg):
        with pytest.raises(MissingReferenceError, match="no injected noise"):
            build_reference(ReferenceConfig(kind="simulated_sensor"), self.context(ecg, False))

    def test_delay(self, ecg):
        context = self.context(ecg)
        values = build_reference(ReferenceConfig(kind="delayed_input", delay_ms=100), context)
        assert np.array_equal(values.values[36:], context.signal[:-36])
        assert not values.privileged

    def test_own_channel_is_refused(self, ecg):
        context = self.context(ecg, channel_provider=ecg.channel, primary_channel=0)
        with pytest.raises(MissingReferenceError, match="being cleaned"):
            build_reference(ReferenceConfig(kind="channel", channel=0), context)

    def test_ecg_leakage_damages_the_output(self, ecg):
        """The textbook hazard: a reference containing ECG cancels part of the ECG."""
        context = self.context(ecg)
        errors = []
        for leakage in (0.0, 3.0):
            reference = build_reference(ReferenceConfig(
                kind="simulated_sensor", sensor_noise_ratio=0, ecg_leakage=leakage), context)
            y = run("rls", context.signal, reference.values, length=2, forgetting=1.0).output
            errors.append(np.std(y - context.clean))
        assert errors[0] < 0.01
        assert errors[1] > 20 * errors[0]


def test_convergence_estimate_follows_theory():
    """Compare with the mean-weight recursion w <- w + mu R (w_opt - w) of NLMS.

    R is the mean of u u^T / (u^T u). Its eigenvalues differ for a sinusoid seen through two
    taps, so there is a fast and a slow mode and no single time constant.
    """
    step = 0.01
    t = np.arange(int(40 * FS)) / FS
    u = np.sin(2 * np.pi * 60 * t)
    clean = 0.1 * np.sin(2 * np.pi * 60 * t + 0.7)
    noise = np.random.default_rng(3).normal(0, 0.05, t.size)
    result = run("nlms", clean + noise, u, length=2, step_size=step)

    taps = np.stack([u[1:], u[:-1]], axis=1)
    optimum = np.linalg.lstsq(taps, clean[1:], rcond=None)[0]
    normalised = taps / np.linalg.norm(taps, axis=1, keepdims=True)
    correlation = normalised.T @ normalised / len(normalised)
    weights, samples = np.zeros(2), 0
    while np.linalg.norm(weights) < 0.9 * np.linalg.norm(optimum):
        weights = weights + step * correlation @ (optimum - weights)
        samples += 1
    assert result.diagnostics["convergence_time_s"] == pytest.approx(samples / FS, abs=0.5)


def test_convergence_estimate_finds_a_late_change():
    t = np.arange(int(40 * FS)) / FS
    primary = np.where(t >= 10, 0.1 * np.sin(2 * np.pi * 60 * t), 0.0)
    result = run("nlms", primary, np.sin(2 * np.pi * 60 * t), length=2, step_size=0.05)
    assert 10 <= result.diagnostics["convergence_time_s"] <= 11


class TestTheory:
    """Steady state and misadjustment against the textbook results for white references."""

    PATH = np.array([0.5, -0.3, 0.2, 0.1, 0.05, -0.1, 0.1, 0.02])
    N = 60000

    def signals(self, rng):
        u, v = rng.standard_normal(self.N), 0.3 * rng.standard_normal(self.N)
        return np.convolve(u, self.PATH)[: self.N] + v, u, v

    @pytest.mark.parametrize(("name", "params", "expected"), [
        ("lms", {"length": 8, "step_size": 0.01}, 0.01 * 8 / 2),
        ("nlms", {"length": 32, "step_size": 0.2}, 0.2 / 1.8),
        ("nlms", {"length": 32, "step_size": 0.6}, 0.6 / 1.4),
        ("rls", {"length": 8, "forgetting": 0.99}, 8 * 0.01 / 1.99),
        ("rls", {"length": 8, "forgetting": 0.98}, 8 * 0.02 / 1.98)])
    def test_excess_error_grows_with_the_step(self, rng, name, params, expected):
        d, u, v = self.signals(rng)
        output = ALGORITHMS.get(name).process(d, 360.0, params, u).output
        excess = np.mean((output - v)[10000:] ** 2) / np.mean(v**2)
        assert excess == pytest.approx(expected, rel=0.15)

    @pytest.mark.parametrize("length", [2, 4, 6, 8, 16])
    def test_a_short_filter_leaves_the_rest_of_the_path(self, rng, length):
        u = rng.standard_normal(self.N)
        d = np.convolve(u, self.PATH)[: self.N]
        output = ALGORITHMS.get("rls").process(
            d, 360.0, {"length": length, "forgetting": 1.0}, u).output
        assert np.mean(output[5000:] ** 2) == pytest.approx(
            np.sum(self.PATH[length:] ** 2), rel=0.05, abs=1e-9)

    @pytest.mark.parametrize("name", ["lms", "nlms", "rls"])
    def test_the_first_output_is_the_input(self, rng, name):
        """All weights start at zero."""
        d, u = rng.standard_normal(500), rng.standard_normal(500)
        result = ALGORITHMS.get(name).process(d, 360.0, {}, u)
        assert result.output[0] == d[0]

    @pytest.mark.parametrize(("name", "slow", "fast"), [
        ("lms", {"step_size": 0.001}, {"step_size": 0.02}),
        ("nlms", {"step_size": 0.01}, {"step_size": 0.3}),
        ("rls", {"forgetting": 1.0}, {"forgetting": 0.99})])
    def test_tracking_a_changed_path_needs_a_large_step(self, rng, name, slow, fast):
        u = rng.standard_normal(20000)
        d = np.convolve(u, self.PATH)[:20000]
        d[10000:] = np.convolve(u, -self.PATH)[10000:20000]
        errors = [np.mean(ALGORITHMS.get(name).process(
            d, 360.0, {"length": 8} | params, u).output[11000:13000] ** 2)
            for params in (slow, fast)]
        assert errors[1] < 0.05 * errors[0]

    def test_lms_can_diverge_when_the_noise_gets_stronger(self, rng):
        """The limit uses the mean power of the reference, not the local one."""
        u = rng.standard_normal(20000) * np.where(np.arange(20000) < 18000, 0.1, 3.0)
        d = np.convolve(u, self.PATH)[:20000] + 0.1 * rng.standard_normal(20000)
        params = {"length": 8, "step_size": 0.25}
        with pytest.raises(NumericalInstabilityError):
            ALGORITHMS.get("lms").process(d, 360.0, params, u)
        assert np.isfinite(ALGORITHMS.get("nlms").process(d, 360.0, params, u).output).all()

    @pytest.mark.parametrize("name", ["nlms", "rls"])
    @pytest.mark.parametrize("scale", [1e-6, 1e6])
    def test_the_unit_does_not_matter(self, rng, name, scale):
        d, u, _ = (part[:5000] for part in self.signals(rng))
        params = {"length": 8}
        one = ALGORITHMS.get(name).process(d, 360.0, params, u).output
        other = ALGORITHMS.get(name).process(scale * d, 360.0, params, u).output
        np.testing.assert_allclose(other / scale, one, rtol=1e-6, atol=1e-9)


@pytest.fixture(scope="module")
def clean():
    return generate_ecg({"duration_s": 60.0, "seed": 5}).channel(0)


class TestExamination:
    def test_a_sensor_without_ecg_passes(self, clean, rng):
        source = rng.standard_normal(clean.size)
        result = examine_reference(clean + 0.2 * np.convolve(source, [1, .5])[: clean.size],
                                   source, 360.0)
        assert result.related is True
        assert result.contains_heartbeat is False

    def test_the_heartbeat_is_found_in_another_lead(self, clean, rng):
        result = examine_reference(clean, 0.5 * clean + 0.01 * rng.standard_normal(clean.size),
                                   360.0)
        assert result.contains_heartbeat is True
        assert result.beat_share > 0.8

    def test_unrelated_noise_is_called_related_no_more_often_than_stated(self, rng):
        related = sum(bool(examine_reference(
            rng.standard_normal(10800), rng.standard_normal(10800), 360.0).related)
            for _ in range(100))
        assert related <= 5  # expected 1; more than 5 has a probability below 0.1 %

    def test_what_cannot_be_judged_is_not_claimed(self, clean, rng):
        short = examine_reference(clean[:2000], rng.standard_normal(2000), 360.0)
        assert short.related is None
        assert short.contains_heartbeat is None
        constant = examine_reference(clean, np.ones(clean.size), 360.0)
        assert constant.related is False

    def test_every_kind_states_source_setup_and_assumptions(self):
        for kind in get_args(ReferenceConfig.model_fields["kind"].annotation):
            facts = REFERENCE_FACTS[kind]
            assert all((facts.source, facts.setup, facts.assumptions))
        assert "Simulated" in REFERENCE_FACTS["simulated_sensor"].setup
