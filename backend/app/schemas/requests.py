"""Request bodies. Scientific configuration models are shared with the research engine."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from research_engine.evaluation import EvaluationConfig
from research_engine.experiments import MethodConfig, RecordingSelection
from research_engine.experiments.analysis import Correction
from research_engine.noise_models import NoiseConfig
from research_engine.quality_assessment import QualityConfig, QualityRule, ScoreConfig


def _not_blank(text: str) -> str:
    if not text.strip():
        raise ValueError("must not be blank")
    return text


Name = Annotated[str, Field(max_length=200), AfterValidator(_not_blank)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SyntheticRequest(Request):
    name: Name | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class NoisyRequest(Request):
    """A noise condition to be stored as a recording of its own."""

    name: Name | None = None
    selection: RecordingSelection
    noise: NoiseConfig
    seed: int = Field(default=1, ge=0, lt=2**32)


class ProcessedRequest(Request):
    """A method whose output is to be stored as a recording of its own."""

    name: Name | None = None
    selection: RecordingSelection
    method: MethodConfig
    noise: NoiseConfig | None = None
    seed: int = Field(default=1, ge=0, lt=2**32)
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)


class DirectoryRequest(Request):
    directory: str = Field(min_length=1, max_length=4096)


class WfdbPathRequest(DirectoryRequest):
    record: str = Field(min_length=1, max_length=200)
    annotator: str | None = Field(default="atr", pattern=r"^[A-Za-z0-9_]{1,16}$")
    dataset: str | None = Field(default=None, max_length=100)


class View(Request):
    """Part of the segment to display, in seconds from the start of the recording."""

    start_s: float | None = Field(default=None, allow_inf_nan=False)
    end_s: float | None = Field(default=None, allow_inf_nan=False)
    max_points: int = Field(default=4000, ge=200, le=50000)
    #: Spectrograms of the whole segment are large, so they are sent on request only.
    spectrograms: bool = False


class SpectrumRequest(Request):
    selection: RecordingSelection
    window: Literal["hann", "hamming", "blackman", "boxcar"] = "hann"
    welch_segment_s: float = Field(default=4.0, gt=0, le=600)
    spectrogram_window_s: float = Field(default=0.5, gt=0, le=60)
    max_points: int = Field(default=4000, ge=200, le=50000)


class PreviewRequest(Request):
    """A condition with any number of methods applied to it. Nothing is stored."""

    selection: RecordingSelection
    noise: NoiseConfig | None = None
    seed: int = Field(default=1, ge=0, lt=2**32)
    methods: list[MethodConfig] = Field(default_factory=list, max_length=6)
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)
    view: View = Field(default_factory=View)


class ResponseRequest(Request):
    fs: float = Field(gt=0, allow_inf_nan=False)
    methods: list[MethodConfig] = Field(min_length=1, max_length=6)


class QualityRequest(Request):
    selection: RecordingSelection
    noise: NoiseConfig | None = None
    seed: int = Field(default=1, ge=0, lt=2**32)
    config: QualityConfig = Field(default_factory=QualityConfig)
    rules: list[QualityRule] = Field(default_factory=list, max_length=20)
    #: Combined score to compute for every window.
    score: ScoreConfig | None = None
    #: SNR below which a window counts as low quality. Chosen by the researcher.
    snr_threshold_db: float | None = Field(default=None, allow_inf_nan=False)


class AnalysisOptions(Request):
    """How the runs of an experiment are selected and compared. ``None`` selects everything."""

    baseline: str | None = None
    confidence: float = Field(default=0.95, gt=0, lt=1)
    #: What the Holm correction covers: the methods within one condition, or all comparisons.
    correction: Correction = "condition"
    methods: list[str] | None = None
    conditions: list[str] | None = None
    recordings: list[str] | None = None


class DesignFile(Request):
    """The content of a design file, checked by :mod:`backend.app.services.designs`."""

    document: dict[str, Any]


class ProjectText(Request):
    name: Name
    description: str = Field(max_length=5000)
    research_question: Annotated[str, Field(max_length=2000), AfterValidator(_not_blank)]
    hypothesis: str = Field(max_length=2000)
    notes: str = Field(default="", max_length=20000)
