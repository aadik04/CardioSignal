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
ProcessingClass = Literal["causal", "offline_zero_phase", "offline_block"]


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
    is_processed: bool = Field(
        default=False, description="Whether the signal is the output of an algorithm")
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


class NoiseShareOut(Answer):
    type: str
    name: str
    input_rms: float
    output_rms: float | None = Field(description="None if the method is not linear")
    reduction_db: float | None


class ErrorBreakdownOut(Answer):
    """Distortion and residue of each noise type. Exact, and therefore for linear methods only."""

    available: bool
    reason: str | None
    distortion_rms: float | None
    sources: list[NoiseShareOut]


class AverageBeatOut(Answer):
    """Median of the normal beats. Time in seconds from the R peak of the reference."""

    t: list[float]
    reference: list[float]
    output: list[float]
    beats: int


class StepOut(Answer):
    algorithm: str
    name: str
    version: str
    parameters: dict[str, Any]
    processing_class: ProcessingClass
    diagnostics: dict[str, Any]
    delay_samples: float | None
    transient_s: float
    reference: dict[str, Any] | None
    elapsed_s: float


class CompletedMethodOut(Answer):
    label: str
    status: Literal["completed"]
    output: TraceOut
    output_psd: PsdOut
    removed: TraceOut = Field(description="Input minus output: what the method took away")
    residual: TraceOut | None = Field(description="Output minus reference, if there is one")
    traces: dict[str, TraceOut]
    processing_class: ProcessingClass
    uses_privileged_reference: bool
    settling_s: float
    elapsed_s: float
    steps: list[StepOut]
    warnings: list[str]
    input_metrics: dict[str, float | None]
    output_metrics: dict[str, float | None]
    unavailable: dict[str, str]
    beat_counts: dict[str, int] | None
    band_powers: list[dict[str, Any]]
    evaluation_window_s: tuple[float, float]
    error_breakdown: ErrorBreakdownOut | None
    average_beat: AverageBeatOut | None
    output_spectrogram: SpectrogramViewOut | None = None


class ErrorOut(Answer):
    code: str
    message: str


class FailedMethodOut(Answer):
    label: str
    status: Literal["failed"]
    error: ErrorOut


class PreviewOut(Answer):
    condition: ConditionOut
    methods: list[CompletedMethodOut | FailedMethodOut]


class MarkOut(Answer):
    frequency_hz: float
    kind: Literal["cutoff", "notch"]
    meaning: str
    level_db: float | None


class PromiseOut(Answer):
    label: str
    value: str


class DesignOut(Answer):
    """What one step was designed to be."""

    name: str
    order: int
    order_explanation: str
    passes: int
    marks: list[MarkOut]
    promises: list[PromiseOut]


class ResponseOut(Answer):
    """Effective response of a chain, with the passes of the chosen mode."""

    label: str
    available: Literal[True]
    f: list[float]
    magnitude_db: list[float]
    phase_deg: Values = Field(description="None where the frequency is removed completely")
    group_delay_ms: Values | None
    designs: list[DesignOut]
    half_power_hz: list[float] = Field(description="Measured frequencies with a gain of -3 dB")
    peak_gain_db: float
    qrs_delay_ms: float | None
    qrs_delay_variation_ms: float | None


class NoResponseOut(Answer):
    label: str
    available: Literal[False]
    reason: str
