"""Saved designs, which can be changed until they are run."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response
from pydantic import ValidationError

from research_engine.core import InvalidParameterError
from research_engine.experiments import ExperimentConfig

from ..schemas.requests import DesignFile
from ..schemas.responses import SavedDesignOut
from ..services.designs import read_design
from .dependencies import ServicesDep
from .recordings import attachment

router = APIRouter(prefix="/designs", tags=["designs"])


@router.get("", response_model=list[SavedDesignOut])
def list_designs(services: ServicesDep) -> list[dict[str, Any]]:
    return services.designs.all()


@router.post("", status_code=201, response_model=SavedDesignOut)
def save_design(config: ExperimentConfig, services: ServicesDep) -> dict[str, Any]:
    """Save under the name in the configuration, which must be new."""
    return services.designs.save(config)


@router.put("/{design_id}", response_model=SavedDesignOut)
def update_design(
    design_id: str, config: ExperimentConfig, services: ServicesDep
) -> dict[str, Any]:
    """Replace a saved design. Experiments that used it keep their own copy."""
    return services.designs.save(config, design_id)


@router.delete("/{design_id}", status_code=204)
def delete_design(design_id: str, services: ServicesDep) -> None:
    services.designs.delete(design_id)


@router.get("/{design_id}/design.json")
def export_design(design_id: str, services: ServicesDep) -> Response:
    """The design as a file for another project."""
    name = services.designs.get(design_id)["name"]
    return Response(services.designs.export(design_id), media_type="application/json",
                    headers=attachment(f"{name}.json"))


@router.post("/read")
def read(file: DesignFile, services: ServicesDep) -> dict[str, Any]:
    """Translate a design file for this project. Synthetic recordings are created if missing."""
    try:
        config = read_design(file.document, services.recordings)
    except ValidationError as error:
        first = error.errors()[0]
        place = " > ".join(str(part) for part in first["loc"])
        raise InvalidParameterError(
            f"The design in the file is not valid. {place}: "
            f"{first['msg'].removeprefix('Value error, ')}") from None
    return config.model_dump(mode="json")
