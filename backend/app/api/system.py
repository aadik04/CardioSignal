"""Health, catalogues, project text and documentation."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter

from research_engine import __version__
from research_engine.adaptive import REFERENCE_FACTS
from research_engine.components import PLUGINS
from research_engine.core import ALGORITHMS
from research_engine.data import DATASETS, SYNTHETIC_PARAMETERS
from research_engine.evaluation import EVIDENCE_CATEGORIES, METRICS, REFERENCE_EXPLANATIONS
from research_engine.experiments import environment
from research_engine.noise_models import NOISE_MODELS
from research_engine.quality_assessment import FEATURES, ScoreConfig

from ..schemas.requests import ProjectText
from ..services.documentation import list_documents, read_document
from .dependencies import ServicesDep

router = APIRouter(tags=["system"])


@router.get("/health")
def health(services: ServicesDep) -> dict[str, Any]:
    """Version and environment of the running engine."""
    return {"status": "ok", "version": __version__, "environment": environment(),
            "plugins": PLUGINS, "data_folder": str(services.settings.home)}


@router.get("/catalogue")
def catalogue() -> dict[str, Any]:
    """Everything the interface needs to build its forms and explanations."""
    return {
        "algorithms": [algorithm.describe() for algorithm in ALGORITHMS.all()],
        "noise_models": [model.describe() for model in NOISE_MODELS.values()],
        "metrics": [spec.to_dict() for spec in METRICS.values()],
        "quality_features": [spec.to_dict() for spec in FEATURES.values()],
        "quality_score": ScoreConfig().model_dump(mode="json"),
        "adaptive_references": {kind: asdict(facts) for kind, facts in REFERENCE_FACTS.items()},
        "synthetic_parameters": [spec.to_dict() for spec in SYNTHETIC_PARAMETERS],
        "reference_kinds": REFERENCE_EXPLANATIONS,
        "evidence_categories": EVIDENCE_CATEGORIES,
        "datasets": list(DATASETS),
    }


@router.get("/project")
def project(services: ServicesDep) -> dict[str, Any]:
    return services.project.current()


@router.put("/project")
def update_project(text: ProjectText, services: ServicesDep) -> dict[str, Any]:
    """Save a new revision. Earlier revisions are kept."""
    return services.project.update(text.model_dump())


@router.get("/project/history")
def project_history(services: ServicesDep) -> list[dict[str, Any]]:
    return services.project.history()


@router.get("/documentation")
def documents(services: ServicesDep) -> list[dict[str, str]]:
    return list_documents(services.settings.documentation)


@router.get("/documentation/{slug}")
def document(slug: str, services: ServicesDep) -> dict[str, str]:
    return read_document(services.settings.documentation, slug)
