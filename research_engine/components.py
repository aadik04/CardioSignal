"""Loads every built-in component and plugin into the registries."""

from __future__ import annotations

import importlib
import pkgutil

from . import (  # noqa: F401  (registration)
    adaptive,
    filtering,
    noise_models,
    plugins,
    quality_aware,
    wavelets,
)


def load_plugins() -> list[str]:
    """Import all modules in :mod:`research_engine.plugins` without a leading underscore.

    Errors are not suppressed: a plugin that cannot be imported should stop the program rather
    than be silently missing from an experiment.
    """
    names = [info.name for info in pkgutil.iter_modules(plugins.__path__)]
    loaded = sorted(name for name in names if not name.startswith("_"))
    for name in loaded:
        importlib.import_module(f"{plugins.__name__}.{name}")
    return loaded


PLUGINS = load_plugins()
