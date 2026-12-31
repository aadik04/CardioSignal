"""Interactive computations that store nothing."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from research_engine.core import EngineError
from research_engine.experiments import (
    attribute_error,
    build_condition,
    evaluate_signal,
    process_and_evaluate,
)
from research_engine.quality_assessment import (
    SCREENING_CAUTIONS,
    confusion,
    flag_windows,
    quality_windows,
    score_windows,
    screen_features,
    screen_score,
)

from ..schemas.requests import (
    PreviewRequest,
    QualityRequest,
    ResponseRequest,
    SpectrumRequest,
    View,
)
from ..schemas.responses import NoResponseOut, PreviewOut, ResponseOut, SpectrumOut
from ..services.presentation import (
    clean,
    condition_view,
    failed_method,
    method_view,
    response_view,
    spectrum_view,
)
from .dependencies import ServicesDep

router = APIRouter(prefix="/analysis", tags=["analysis"])


@router.post("/spectrum", response_model=SpectrumOut)
def spectrum(body: SpectrumRequest, services: ServicesDep) -> dict[str, Any]:
    condition = build_condition(body.selection, None, 0, services.recordings.get)
    return spectrum_view(condition.signal, condition.fs, condition.bounds[0] / condition.fs, body)


@router.post("/preview", response_model=PreviewOut, response_model_exclude_unset=True)
def preview(body: PreviewRequest, services: ServicesDep) -> dict[str, Any]:
    """Build a condition and apply methods to it. A failing method does not affect the others."""
    condition = build_condition(body.selection, body.noise, body.seed, services.recordings.get)
    result: dict[str, Any] = {
        "condition": condition_view(condition, body.view),
        "methods": [],
    }
    if not body.methods:
        return result
    before = evaluate_signal(condition, condition.signal, body.evaluation)
    for method in body.methods:
        try:
            chain, after = process_and_evaluate(condition, method, body.evaluation)
            breakdown = attribute_error(condition, method, chain, body.evaluation)
        except EngineError as error:
            result["methods"].append(failed_method(method.label, error))
        else:
            result["methods"].append(
                method_view(condition, method, chain, before, after, breakdown, body.view)
            )
    return result


@router.post("/response", response_model=list[ResponseOut | NoResponseOut])
def response(body: ResponseRequest) -> list[dict[str, Any]]:
    """Frequency responses, where they exist."""
    views = []
    for method in body.methods:
        try:
            views.append(response_view(method, body.fs))
        except EngineError as error:
            views.append({"label": method.label, "available": False, "reason": str(error)})
    return views


@router.post("/quality")
def quality(body: QualityRequest, services: ServicesDep) -> dict[str, Any]:
    """Windowed quality indicators, optional rules, and their validity where it can be checked."""
    condition = build_condition(body.selection, body.noise, body.seed, services.recordings.get)
    # Comparing a signal with itself says nothing, so a reference counts only if it differs.
    reference = None if condition.reference is condition.signal else condition.reference
    windows = quality_windows(condition.signal, condition.fs, body.config, reference,
                              condition.missing)
    flags = flag_windows(windows, body.rules) if body.rules else None
    scores = score_windows(windows, body.score) if body.score else None
    offset = condition.bounds[0] / condition.fs
    result: dict[str, Any] = {
        "condition": condition_view(condition, View()),
        "windows": [
            {"start_s": window.start_s + offset, "end_s": window.end_s + offset,
             "features": window.features, "noise_free": window.noise_free,
             "flagged": flags[index] if flags is not None else None,
             "score": scores[index] if scores is not None else None}
            for index, window in enumerate(windows)
        ],
        "screening": None,
        "score_screening": None,
        "confusion": None,
        "cautions": list(SCREENING_CAUTIONS),
    }
    if body.snr_threshold_db is not None:
        result["screening"] = screen_features(windows, body.snr_threshold_db)
        if scores is not None:
            result["score_screening"] = screen_score(windows, scores, body.snr_threshold_db)
        if flags is not None:
            result["confusion"] = confusion(windows, flags, body.snr_threshold_db)
    return clean(result)
