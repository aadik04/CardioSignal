import numpy as np
import pytest

from research_engine.core import ALGORITHMS, InvalidParameterError
from research_engine.data import generate_ecg
from research_engine.wavelets.denoise import (
    bayes_threshold,
    mad_sigma,
    minimax_threshold,
    sure_threshold,
    universal_threshold,
)

FS = 360.0


def run(x, **params):
    return ALGORITHMS.get("wavelet").process(x, FS, params)


@pytest.mark.parametrize("wavelet", ["db1", "db4", "sym8", "coif3", "bior3.5"])
@pytest.mark.parametrize("n", [4096, 3601])
def test_zero_threshold_reconstructs_perfectly(rng, wavelet, n):
    x = rng.standard_normal(n)
    y = run(x, wavelet=wavelet, threshold_rule="manual", manual_threshold=0.0).output
    assert y == pytest.approx(x, abs=1e-10)


def test_noise_estimate_recovers_the_true_sigma(ecg, rng):
    x = ecg.channel(0) + 0.05 * rng.standard_normal(ecg.n_samples)
    assert run(x).diagnostics["noise_sigma_estimate"] == pytest.approx(0.05, rel=0.05)


def test_threshold_formulas():
    assert universal_threshold(2.0, 1000) == pytest.approx(2 * np.sqrt(2 * np.log(1000)))
    assert minimax_threshold(1.0, 32) == 0
    assert minimax_threshold(2.0, 1024) == pytest.approx(2 * (0.3936 + 1.829))
    assert mad_sigma(np.array([-1.0, 0.0, 1.0])) == pytest.approx(1 / 0.6744897501960817)


@pytest.mark.parametrize("seed", range(5))
def test_sure_threshold_is_the_global_minimum(seed):
    """Compare the closed form with a brute-force risk evaluation on a fine grid."""
    rng = np.random.default_rng(seed)
    sigma = 0.5
    d = sigma * rng.standard_normal(300)
    d[:20] += 3.0

    def risk(t):
        z = np.abs(d) / sigma
        return z.size - 2 * np.sum(z <= t) + np.sum(np.minimum(z, t) ** 2)

    best = risk(sure_threshold(d, sigma) / sigma * (1 + 1e-12))
    assert best <= min(risk(t) for t in np.linspace(0, 8, 4000)) + 1e-9


def test_sure_estimates_the_true_risk():
    """SURE is unbiased: its mean equals the mean loss of soft thresholding."""
    rng = np.random.default_rng(0)
    truth = np.concatenate([np.full(50, 4.0), np.zeros(450)])
    t, losses, estimates = 1.5, [], []
    for _ in range(400):
        d = truth + rng.standard_normal(500)
        shrunk = np.sign(d) * np.maximum(np.abs(d) - t, 0)
        losses.append(np.sum((shrunk - truth) ** 2))
        estimates.append(500 - 2 * np.sum(np.abs(d) <= t) + np.sum(np.minimum(np.abs(d), t) ** 2))
    assert np.mean(estimates) == pytest.approx(np.mean(losses), rel=0.02)


def test_bayes_threshold():
    d = np.array([3.0, -3.0, 3.0, -3.0])
    assert bayes_threshold(d, 1.0) == pytest.approx(1 / np.sqrt(8))
    assert bayes_threshold(d, 5.0) == 3.0  # indistinguishable from noise: remove the level


@pytest.mark.parametrize("rule", ["universal", "minimax", "sure", "bayes"])
@pytest.mark.parametrize("shrinkage", ["soft", "hard", "garrote"])
def test_white_noise_is_reduced(ecg, rng, rule, shrinkage):
    clean = ecg.channel(0)
    noisy = clean + 0.1 * rng.standard_normal(clean.size)
    y = run(noisy, threshold_rule=rule, shrinkage=shrinkage).output
    assert np.mean((y - clean) ** 2) < 0.5 * np.mean((noisy - clean) ** 2)


def test_per_level_estimate_handles_coloured_noise(ecg):
    clean = ecg.channel(0)
    hum = 0.2 * np.sin(2 * np.pi * 60 * np.arange(clean.size) / FS)
    per_level = run(clean + hum, noise_estimate="per_level").output
    overall = run(clean + hum, noise_estimate="global").output
    assert np.std(per_level - clean) < np.std(overall - clean)


def test_approximation_removal_takes_out_drift(ecg):
    x = ecg.channel(0)
    drift = 0.5 * np.sin(2 * np.pi * 0.1 * np.arange(x.size) / FS)
    settings = {"level": 8, "threshold_rule": "manual", "manual_threshold": 0.0}
    kept = run(x + drift, **settings).output
    removed = run(x + drift, remove_approximation=True, **settings)
    assert removed.diagnostics["approximation_upper_hz"] == pytest.approx(FS / 512)
    centred = x - x.mean()
    assert np.std(removed.output - centred) < 0.3 * np.std(kept - x)


def test_exact_zero_coefficients_do_not_break_the_garrote():
    x = np.zeros(2048)
    x[1000] = 1.0
    assert np.isfinite(run(x, shrinkage="garrote", threshold_rule="manual").output).all()


def test_too_deep_decomposition_is_refused():
    with pytest.raises(InvalidParameterError, match="too deep"):
        run(np.ones(256), level=10)


def test_per_level_estimates_warn_where_the_ecg_dominates():
    x = np.array(generate_ecg({"duration_s": 20}).signals)[:, 0]
    settings = {"wavelet": "sym8", "level": 8, "threshold_rule": "sure"}
    wavelet = ALGORITHMS.get("wavelet")
    risky = wavelet.process(x, 360.0, settings | {"noise_estimate": "per_level"})
    safe = wavelet.process(x, 360.0, settings)
    assert any("mostly measure the ECG" in text for text in risky.warnings)
    assert safe.warnings == []
    # The warning is justified: on a noise-free ECG the risky setting distorts far more.
    assert np.std(risky.output - x) > 20 * np.std(safe.output - x)
