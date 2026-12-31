"""Response bodies of recordings and signal analysis.

FastAPI validates every answer against these models and publishes them in the API reference. Fields
that the models do not know are an error, so an answer cannot drift from its description unnoticed.
Descriptions stored by earlier versions lack the newer fields, which therefore have defaults.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

#: Display values. ``None`` marks a missing sample or a level of minus infinity.
Values = list[float | None]
Settings = dict[str, float | int | str]


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ChannelOut(Answer):
    index: int
    name: str
    unit: str = Field(description="Physical unit, or 'unknown'")
    minimum: float | None
    maximum: float | None
    mean: float | None
    sd: float | None
    missing_samples: int
    gaps: int


class AnnotationsOut(Answer):
    source: str
    total: int
    beats: int


class SourceOut(Answer):
    path: str
    sha256: str


class RecordingOut(Answer):
    id: str
    name: str
    created_at: str
    digest: str = Field(description="SHA-256 of the samples and the sampling frequency")
    origin: Literal["synthetic", "measured"]
    source_format: str
    dataset: str | None
    fs: float = Field(gt=0, description="Sampling frequency in Hz")
    nyquist_hz: float
    n_samples: int
    duration_s: float
    start_time_s: float | None = Field(
        default=None, description="Time stamp of the first sample in the source file")
    channels: list[ChannelOut]
    annotations: AnnotationsOut | None
    has_ground_truth: bool = Field(
        default=False, description="Whether the clean signal and the noise are stored as well")
    warnings: list[str] = []
    metadata: dict[str, Any]
    provenance: list[dict[str, Any]]
    sources: list[SourceOut]


class SavedRecordingOut(RecordingOut):
    already_existed: bool


class FolderOut(Answer):
    directory: str
    records: list[str]


class TraceOut(Answer):
    """A waveform for display, reduced to its envelope if ``decimated``."""

    t: list[float]
    y: Values
    decimated: bool
    total_samples: int


class StatisticsOut(Answer):
    minimum: float | None
    maximum: float | None
    mean: float | None
    sd: float | None
    missing_samples: int


class SignalOut(TraceOut):
    fs: float
    unit: str
    channel_name: str
    component: Literal["observed", "clean", "noise"]
    beats_s: list[float]
    statistics: StatisticsOut


class PsdOut(Answer):
    f: list[float]
    p: list[float]
    settings: Settings


class AmplitudeOut(Answer):
    f: list[float]
    a: list[float]
    decimated: bool
    settings: Settings


class SpectrogramOut(Answer):
    t: list[float]
    f: list[float]
    db: list[Values]
    settings: Settings


class SpectrogramViewOut(Answer):
    spectrogram: SpectrogramOut | None
    spectrogram_unavailable: str | None


class SpectrumOut(SpectrogramViewOut):
    amplitude: AmplitudeOut
    psd: PsdOut


class SnrCheckOut(Answer):
    """The requested SNR against the one measured on noisy minus clean signal."""

    definition: Literal["power", "qrs_amplitude"]
    scope: Literal["segment", "active"]
    target_db: float
    measured_db: float
    deviation_db: float


class NoiseComponentOut(Answer):
    type: str
    name: str
    version: str
    parameters: dict[str, Any]
    onset_s: float
    end_s: float
    rms_amplitude: float
    peak_amplitude: float
    waveform: TraceOut | None = Field(description="Sent if there are several components")


class NoiseOut(Answer):
    waveform: TraceOut
    psd: PsdOut
    components: list[NoiseComponentOut]
    achieved: dict[str, float | None]
    check: SnrCheckOut | None
    stored: bool = Field(description="Whether the noise came with the recording")


class ConditionOut(Answer):
    recording_id: str
    recording_name: str
    origin: Literal["synthetic", "measured"]
    channel: int
    unit: str
    fs: float
    segment_s: tuple[float, float]
    noise_label: str
    seed: int
    reference_kind: str
    reference_explanation: str
    notes: list[str]
    signal: TraceOut
    signal_psd: PsdOut
    reference: TraceOut | None
    reference_psd: PsdOut | None
    noise: NoiseOut | None
    beats_s: list[float] | None
    signal_spectrogram: SpectrogramViewOut | None = None
    reference_spectrogram: SpectrogramViewOut | None = None
    noise_spectrogram: SpectrogramViewOut | None = None


class PreviewOut(Answer):
    condition: ConditionOut
    #: Processed signals and metrics. Their content depends on the methods.
    methods: list[dict[str, Any]]
