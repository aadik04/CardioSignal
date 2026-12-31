"""Access to the services from route functions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

from ..database.store import Store
from ..services.designs import DesignService
from ..services.experiments import ExperimentService
from ..services.project import ProjectService
from ..services.recordings import RecordingService
from ..settings import Settings


@dataclass
class Services:
    settings: Settings
    store: Store
    recordings: RecordingService
    experiments: ExperimentService
    designs: DesignService
    project: ProjectService


def _services(request: Request) -> Services:
    return request.app.state.services


ServicesDep = Annotated[Services, Depends(_services)]
