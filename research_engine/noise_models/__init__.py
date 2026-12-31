"""Mathematically defined noise and its combination at a controlled level."""

from .config import NoiseComponentConfig, NoiseConfig
from .mixer import (
    Mixture,
    NoiseRealisation,
    describe_stored_noise,
    generate_noise,
    inject_noise,
    power_snr_db,
    snr_db,
)
from .models import NOISE_MODELS, NoiseModel, get_noise_model, register_noise_model

__all__ = [
    "NOISE_MODELS", "Mixture", "NoiseComponentConfig", "NoiseConfig", "NoiseModel",
    "NoiseRealisation", "describe_stored_noise", "generate_noise", "get_noise_model",
    "inject_noise", "power_snr_db", "register_noise_model", "snr_db",
]
