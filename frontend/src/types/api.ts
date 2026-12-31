/** Contracts of the backend. Field names match the JSON exactly. */

export type ParameterValue = number | string | boolean | null;
export type Parameters = Record<string, ParameterValue>;

export interface ParameterSpec {
  name: string;
  label: string;
  kind: "float" | "int" | "choice" | "bool";
  default: ParameterValue;
  description: string;
  unit: string;
  minimum: number | null;
  maximum: number | null;
  exclusive_minimum: boolean;
  exclusive_maximum: boolean;
  choices: string[];
  nullable: boolean;
  visible_when: Record<string, ParameterValue[]>;
  /** Heading for parameters that are shown apart from the main ones. */
  group: string;
}

export interface TechnicalDoc {
  principle: string;
  formula: string;
  inputs: string;
  assumptions: string[];
  limitations: string[];
  implementation: string;
  references: string[];
  /** Further properties, e.g. convergence and stability. */
  properties: { label: string; text: string }[];
}

export interface AlgorithmInfo {
  id: string;
  name: string;
  category: string;
  version: string;
  requires_reference: boolean;
  /** A reference is examined and used if suitable, but not needed. */
  optional_reference: boolean;
  /** Superposition holds, so the error can be split by origin. */
  linear: boolean;
  /** Newer algorithms that replace this one. It stays for old experiments. */
  superseded_by: string[];
  parameters: ParameterSpec[];
  documentation: TechnicalDoc;
}

export interface NoiseModelInfo {
  id: string;
  name: string;
  version: string;
  parameters: ParameterSpec[];
  documentation: TechnicalDoc;
}

export interface MetricInfo {
  id: string;
  name: string;
  unit: string;
  better: "higher" | "lower" | "zero";
  requires: "reference" | "beats" | "reference+beats" | "nothing";
  formula: string;
  meaning: string;
  caution: string;
  /** Zero means "none", so the length of a bar can be read. */
  meaningful_zero: boolean;
}

/** What served as clean reference. The three kinds answer different questions. */
export interface EvidenceCategory {
  number: number;
  name: string;
  explanation: string;
}

export interface QualityFeatureInfo {
  id: string;
  name: string;
  unit: string;
  formula: string;
  meaning: string;
  /** What the indicator can reveal. */
  detects: string;
  limitation: string;
  /** Fixed settings of the computation. */
  parameters: string;
  minimum_window_s: number;
}

export interface ScoreComponent {
  feature: string;
  /** Value that counts as 1, and value that counts as 0. */
  good: number;
  poor: number;
  weight: number;
}

export interface ScoreConfig {
  components: ScoreComponent[];
  combine: "mean" | "lowest";
}

export interface ReferenceFacts {
  name: string;
  source: string;
  setup: string;
  assumptions: string[];
}

export interface DatasetInfo {
  id: string;
  name: string;
  version: string;
  url: string;
  doi: string;
  licence: string;
  access: string;
  size_mb: number;
  contents: string;
  records: string[] | null;
  citation: string;
  notes: string[];
}

export interface Catalogue {
  algorithms: AlgorithmInfo[];
  noise_models: NoiseModelInfo[];
  metrics: MetricInfo[];
  quality_features: QualityFeatureInfo[];
  quality_score: ScoreConfig;
  adaptive_references: Record<string, ReferenceFacts>;
  synthetic_parameters: ParameterSpec[];
  reference_kinds: Record<string, string>;
  evidence_categories: Record<string, EvidenceCategory>;
  datasets: DatasetInfo[];
}

export interface Health {
  status: string;
  version: string;
  environment: Record<string, string>;
  plugins: string[];
  data_folder: string;
}

export interface Project {
  revision: number;
  created_at: string;
  name: string;
  description: string;
  research_question: string;
  hypothesis: string;
  notes: string;
}

export interface ChannelInfo {
  index: number;
  name: string;
  unit: string;
  minimum: number | null;
  maximum: number | null;
  mean: number | null;
  sd: number | null;
  missing_samples: number;
  gaps: number;
}

export interface Recording {
  id: string;
  name: string;
  created_at: string;
  digest: string;
  origin: "synthetic" | "measured";
  source_format: string;
  dataset: string | null;
  fs: number;
  nyquist_hz: number;
  n_samples: number;
  duration_s: number;
  /** Time stamp of the first sample in the source file. */
  start_time_s: number | null;
  channels: ChannelInfo[];
  annotations: { source: string; total: number; beats: number } | null;
  /** The clean signal and the noise are stored with this noisy recording. */
  has_ground_truth: boolean;
  /** The signal is the output of an algorithm. `metadata.processing` tells its history. */
  is_processed: boolean;
  warnings: string[];
  metadata: Record<string, unknown>;
  provenance: Record<string, unknown>[];
  sources: { path: string; sha256: string }[];
  already_existed?: boolean;
}

export interface TraceData {
  t: number[];
  y: (number | null)[];
  decimated: boolean;
  total_samples: number;
}

/** Which part of a noisy recording: what was observed, or one of the two signals it is made of. */
export type SignalComponent = "observed" | "clean" | "noise";

export interface SignalView extends TraceData {
  component: SignalComponent;
  fs: number;
  unit: string;
  channel_name: string;
  beats_s: number[];
  statistics: {
    minimum: number | null;
    maximum: number | null;
    mean: number | null;
    sd: number | null;
    missing_samples: number;
  };
}

export interface PsdData {
  f: number[];
  p: number[];
  settings: Record<string, number | string>;
}

export interface Spectrogram {
  t: number[];
  f: number[];
  db: (number | null)[][];
  settings: Record<string, number | string>;
}

export interface SpectrogramView {
  spectrogram: Spectrogram | null;
  spectrogram_unavailable: string | null;
}

export interface SpectrumView extends SpectrogramView {
  amplitude: { f: number[]; a: number[]; decimated: boolean; settings: Record<string, number | string> };
  psd: PsdData;
}

export interface Selection {
  recording_id: string;
  channel: number;
  start_s: number;
  end_s: number | null;
  missing_policy?: "reject" | "interpolate";
  paired_reference_id?: string | null;
  /** Person or original recording. Recordings with the same name count as one. */
  source?: string | null;
}

export interface NoiseComponent {
  type: string;
  parameters: Parameters;
  weight: number;
  rms_amplitude: number;
  onset_s: number;
  duration_s: number | null;
}

export interface NoiseConfig {
  label: string;
  components: NoiseComponent[];
  level_mode: "snr" | "amplitude";
  target_snr_db: number | null;
  snr_definition: "power" | "qrs_amplitude";
  snr_scope: "segment" | "active";
}

export interface ReferenceConfig {
  kind: "sinusoid" | "channel" | "simulated_sensor" | "delayed_input";
  frequency_hz?: number;
  channel?: number | null;
  delay_ms?: number;
  path?: number[];
  sensor_noise_ratio?: number;
  ecg_leakage?: number;
  noise_component?: number | null;
}

export interface StepConfig {
  algorithm: string;
  parameters: Parameters;
  reference?: ReferenceConfig | null;
}

/** What a reference input shows about itself, measured without ground truth. */
export interface ReferenceExamination {
  related: boolean | null;
  beat_share: number | null;
  contains_heartbeat: boolean | null;
  findings: string[];
}

/** Records of version 0.5 and earlier hold only the first three fields. */
export interface ReferenceRecord {
  description: string;
  privileged: boolean;
  warnings: string[];
  type?: string;
  source?: string;
  setup?: string;
  assumptions?: string[];
  examination?: ReferenceExamination | null;
}

/** Everything a quality-aware algorithm decided. */
export interface DecisionRecord {
  mode: "rules" | "always";
  overlap_s: number;
  rules: {
    id: string;
    finding: string;
    action: string | null;
    consequence: string;
    kind: "process" | "withhold";
    conditions: { feature: string; name: string; unit: string; above: number }[];
  }[];
  segments: {
    start_s: number;
    end_s: number;
    findings: string[];
    undecided: string[];
    actions: string[];
    reasons: string[];
    before: Metrics;
    after: Metrics;
    change_rms: number;
  }[];
  reference: { used: boolean; reason: string; examination: ReferenceExamination | null };
}

export interface MethodConfig {
  label: string;
  steps: StepConfig[];
}

export interface EvaluationConfig {
  dc_mode: "remove_mean" | "raw";
  edge_exclusion_s: number;
  metrics: string[] | null;
  qrs_tolerance_ms: number;
}

export interface NoiseDetails {
  type: string;
  name: string;
  version: string;
  parameters: Record<string, unknown>;
  onset_s: number;
  end_s: number;
  rms_amplitude: number;
  peak_amplitude: number;
  /** Sent when there are several components. */
  waveform: TraceData | null;
}

/** The requested SNR against the one measured on noisy minus clean signal. */
export interface SnrCheck {
  definition: "power" | "qrs_amplitude";
  scope: "segment" | "active";
  target_db: number;
  measured_db: number;
  deviation_db: number;
}

export interface ConditionView {
  recording_id: string;
  recording_name: string;
  origin: "synthetic" | "measured";
  channel: number;
  unit: string;
  fs: number;
  segment_s: [number, number];
  noise_label: string;
  seed: number;
  reference_kind: string;
  reference_explanation: string;
  notes: string[];
  signal: TraceData;
  signal_psd: PsdData;
  reference: TraceData | null;
  reference_psd: PsdData | null;
  noise: {
    waveform: TraceData;
    psd: PsdData;
    components: NoiseDetails[];
    achieved: Record<string, number | null>;
    /** `null` when amplitudes were set instead of an SNR, and for stored noise. */
    check: SnrCheck | null;
    /** The noise came with the recording. */
    stored: boolean;
  } | null;
  beats_s: number[] | null;
  /** Present when the request asked for spectrograms. */
  signal_spectrogram?: SpectrogramView;
  reference_spectrogram?: SpectrogramView | null;
  noise_spectrogram?: SpectrogramView | null;
}

export type Metrics = Record<string, number | null>;

export interface StepResult {
  algorithm: string;
  name: string;
  version: string;
  parameters: Parameters;
  processing_class: ProcessingClass;
  diagnostics: Record<string, unknown>;
  delay_samples: number | null;
  transient_s: number;
  reference: ReferenceRecord | null;
  elapsed_s: number;
}

export type ProcessingClass = "causal" | "offline_zero_phase" | "offline_block";

/** Distortion and residue of each noise type. Exact, and therefore for linear methods only. */
export interface ErrorBreakdownView {
  available: boolean;
  reason: string | null;
  distortion_rms: number | null;
  sources: { type: string; name: string; input_rms: number; output_rms: number | null; reduction_db: number | null }[];
}

/** History of a filtered recording, stored in `metadata.processing`. */
export interface ProcessingRecord {
  method: MethodConfig;
  processing_class: ProcessingClass;
  steps: StepResult[];
  fs_hz: number;
  source_recording_id: string;
  source_name: string;
  source_digest: string;
  selection: Selection;
  noise: NoiseConfig | null;
  seed: number | null;
  input_digest: string;
  output_digest: string;
  uses_privileged_reference: boolean;
  warnings: string[];
  evaluation: {
    reference_kind: string;
    window_s: [number, number];
    input_metrics: Metrics;
    output_metrics: Metrics;
    unavailable: Record<string, string>;
  };
  engine_version: string;
  environment: Record<string, string>;
}

export interface CompletedMethod {
  label: string;
  status: "completed";
  output: TraceData;
  output_psd: PsdData;
  /** Input minus output: what the method took away. */
  removed: TraceData;
  /** Output minus reference; `null` without a reference. */
  residual: TraceData | null;
  output_spectrogram?: SpectrogramView;
  traces: Record<string, TraceData>;
  processing_class: ProcessingClass;
  uses_privileged_reference: boolean;
  settling_s: number;
  elapsed_s: number | null;
  steps: StepResult[];
  warnings: string[];
  input_metrics: Metrics;
  output_metrics: Metrics;
  unavailable: Record<string, string>;
  beat_counts: Record<string, number> | null;
  band_powers: { band: string; test_power: number; reference_power: number | null }[];
  evaluation_window_s: [number, number];
  /** `null` without known added noise. */
  error_breakdown: ErrorBreakdownView | null;
  /** `null` without a reference or without enough annotated normal beats. */
  average_beat: { t: number[]; reference: number[]; output: number[]; beats: number } | null;
  run_index?: number;
  reproduced?: boolean;
}

export interface FailedMethod {
  label: string;
  status: "failed";
  error: { code: string; message: string };
  run_index?: number;
}

export type MethodView = CompletedMethod | FailedMethod;

export interface PreviewView {
  condition: ConditionView;
  methods: MethodView[];
}

export interface FilterDesign {
  name: string;
  order: number;
  order_explanation: string;
  /** 2 when the filter runs forward and backward. */
  passes: number;
  marks: { frequency_hz: number; kind: "cutoff" | "notch"; meaning: string; level_db: number | null }[];
  promises: { label: string; value: string }[];
}

export interface AvailableResponse {
  label: string;
  available: true;
  f: number[];
  magnitude_db: number[];
  /** `null` where a frequency is removed completely and has no phase. */
  phase_deg: (number | null)[];
  group_delay_ms: (number | null)[] | null;
  designs: FilterDesign[];
  half_power_hz: number[];
  peak_gain_db: number;
  qrs_delay_ms: number | null;
  qrs_delay_variation_ms: number | null;
}

export type ResponseView = AvailableResponse | { label: string; available: false; reason: string };

export interface QualityRule {
  feature: string;
  operator: "below" | "above";
  threshold: number;
}

export interface WindowScore {
  /** Null if an indicator is unavailable. */
  value: number | null;
  qualities: Metrics;
  weakest: string | null;
  missing: string[];
}

export interface ScreeningRow {
  feature: string;
  n_windows: number;
  n_low_quality: number;
  auc: number | null;
  direction: "high" | "low" | null;
  spearman_with_snr: number | null;
}

export interface QualityView {
  condition: ConditionView;
  windows: {
    start_s: number;
    end_s: number;
    features: Metrics;
    noise_free: boolean;
    flagged: boolean | null;
    score: WindowScore | null;
  }[];
  screening: ScreeningRow[] | null;
  score_screening: ScreeningRow | null;
  confusion: {
    true_flag: number;
    false_flag: number;
    missed: number;
    correct_pass: number;
    undecided: number;
    sensitivity: number | null;
    specificity: number | null;
  } | null;
  cautions: string[];
}

export interface ExperimentConfig {
  name: string;
  description: string;
  recordings: Selection[];
  noise_conditions: NoiseConfig[];
  include_clean_condition: boolean;
  seeds: number[];
  methods: MethodConfig[];
  evaluation: EvaluationConfig;
  /** Experiments of earlier versions do not have the last two fields. */
  primary_metric?: string | null;
  store_signals?: boolean;
}

/** A named design that can still be changed. */
export interface SavedDesign {
  id: string;
  name: string;
  created_at: string;
  updated_at: string;
  config: ExperimentConfig;
}

export interface DesignReview {
  runs: number;
  stored_bytes: number;
  /** Independent recordings, the sample size of the statistics. */
  sources: number;
  remarks: { kind: "problem" | "caution" | "note"; text: string }[];
}

export type ExperimentStatus =
  | "queued"
  | "running"
  | "completed"
  | "completed_with_failures"
  | "failed"
  | "cancelled"
  | "interrupted";

export interface Experiment {
  id: string;
  name: string;
  description: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  status: ExperimentStatus;
  error: string | null;
  parent_id: string | null;
  config: ExperimentConfig;
  config_digest: string;
  environment: Record<string, string>;
  total_runs: number;
  finished_runs: number;
  failed_runs: number;
}

export interface Run {
  index: number;
  recording_id: string;
  selection: Selection;
  noise_label: string;
  seed: number;
  method: string;
  status: "completed" | "failed";
  error: { code: string; message: string } | null;
  reference_kind: string | null;
  input_metrics: Metrics;
  output_metrics: Metrics;
  unavailable: Record<string, string>;
  processing_class: ProcessingClass | null;
  uses_privileged_reference: boolean;
  warnings: string[];
  input_digest: string | null;
  output_digest: string | null;
  elapsed_s: number | null;
}

export interface SummaryStatistics {
  n: number;
  mean: number;
  sd: number | null;
  ci_low: number | null;
  ci_high: number | null;
  median: number;
  q1: number;
  q3: number;
  minimum: number;
  maximum: number;
}

export interface PairedComparison {
  method: string;
  baseline: string;
  unit: string;
  n: number;
  mean_difference: number;
  ci_low: number | null;
  ci_high: number | null;
  effect_size_dz: number | null;
  shapiro_p: number | null;
  t_test_p: number | null;
  wilcoxon_p: number | null;
  t_test_p_holm: number | null;
  wilcoxon_p_holm: number | null;
  notes: string[];
}

export interface ConditionInfo {
  label: string;
  types: string[];
  target_snr_db: number | null;
  snr_definition: "power" | "qrs_amplitude" | null;
  /** Conditions that differ only in their target SNR share a series. */
  series: string | null;
}

export interface MethodSummary {
  method: string;
  runs: number;
  failed: number;
  without_value: number;
  reasons: string[];
  summary: SummaryStatistics | null;
  /** One mean per independent recording, or per seed if there is only one recording. */
  values: { unit: string; value: number }[];
  processing_class: ProcessingClass | null;
  uses_privileged_reference: boolean;
}

/** One metric in one noise condition and one category of evidence. */
export interface ConditionSummary {
  noise_label: string;
  condition: ConditionInfo;
  category: string;
  unit: "recording" | "seed" | null;
  signal_unit: string | null;
  methods: MethodSummary[];
  /** The signal before processing. */
  input: SummaryStatistics | null;
  /** Beat detector on the clean reference. */
  detector: SummaryStatistics | null;
  comparisons: PairedComparison[];
  unavailable: string | null;
  window_snr_db: [number, number] | null;
}

export interface SummaryView {
  metric: MetricInfo;
  baseline: string | null;
  confidence: number;
  correction: Correction;
  conditions: ConditionSummary[];
  notes: string[];
}

/** What the Holm correction covers. */
export type Correction = "condition" | "all";

/** Selection of runs and settings of the statistics. Missing lists select everything. */
export interface AnalysisOptions {
  baseline?: string | null;
  confidence?: number;
  correction?: Correction;
  methods?: string[] | null;
  conditions?: string[] | null;
  recordings?: string[] | null;
}

export type SummaryKind = "points" | "bars" | "box" | "lines" | "types";

export interface ExperimentOverview {
  metrics: MetricInfo[];
  conditions: (ConditionInfo & { category: string; window_snr_db: [number, number] | null })[];
  /** `contained_noise` labels the noise that came with the recording. */
  recordings: { id: string; name: string; dataset: string | null; source: string; contained_noise: string | null }[];
  categories: Record<string, EvidenceCategory>;
  default_baseline: string;
  primary_metric: string | null;
  signals_stored: boolean;
}

export interface Verification {
  original_id: string;
  compared_runs: number;
  expected_runs: number;
  identical_runs: number;
  mismatched_runs: number[];
  largest_relative_metric_difference: number;
  environment_changes: Record<string, [string | null, string | null]>;
  complete: boolean;
}
