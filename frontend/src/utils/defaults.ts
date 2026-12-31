import type {
  AlgorithmInfo,
  EvaluationConfig,
  MethodConfig,
  NoiseComponent,
  NoiseConfig,
  ParameterSpec,
  Parameters,
  StepConfig,
} from "../types/api";

export function defaultParameters(specs: ParameterSpec[]): Parameters {
  return Object.fromEntries(specs.map((spec) => [spec.name, spec.default]));
}

export function newComponent(type: string): NoiseComponent {
  return { type, parameters: {}, weight: 1, rms_amplitude: 0.1, onset_s: 0, duration_s: null };
}

export const DEFAULT_NOISE: NoiseConfig = {
  label: "Mixed noise",
  components: [newComponent("baseline_wander"), newComponent("powerline"), newComponent("emg")],
  level_mode: "snr",
  target_snr_db: 5,
  snr_definition: "power",
  snr_scope: "segment",
};

export const DEFAULT_EVALUATION: EvaluationConfig = {
  dc_mode: "remove_mean",
  edge_exclusion_s: 1,
  metrics: null,
  qrs_tolerance_ms: 150,
};

export function newStep(algorithm: AlgorithmInfo): StepConfig {
  return {
    algorithm: algorithm.id,
    parameters: {},
    reference: algorithm.requires_reference ? { kind: "sinusoid", frequency_hz: 60 } : null,
  };
}

/** Starting points. They are common settings from practice, not recommendations. */
export const METHOD_PRESETS: MethodConfig[] = [
  { label: "No processing", steps: [{ algorithm: "identity", parameters: {} }] },
  {
    label: "Band-pass 0.5-40 Hz + notch",
    steps: [
      { algorithm: "butterworth", parameters: { band: "bandpass", low_hz: 0.5, high_hz: 40, order: 4 } },
      { algorithm: "notch", parameters: { frequency_hz: 60 } },
    ],
  },
  {
    label: "Causal band-pass 0.5-40 Hz",
    steps: [
      {
        algorithm: "butterworth",
        parameters: { band: "bandpass", low_hz: 0.5, high_hz: 40, order: 2, mode: "causal" },
      },
    ],
  },
  { label: "High-pass 0.5 Hz", steps: [{ algorithm: "butterworth", parameters: { band: "highpass", low_hz: 0.5, order: 2 } }] },
  { label: "Notch 60 Hz", steps: [{ algorithm: "notch", parameters: { frequency_hz: 60 } }] },
  { label: "Chebyshev I band-pass", steps: [{ algorithm: "chebyshev1", parameters: {} }] },
  { label: "Chebyshev II band-pass", steps: [{ algorithm: "chebyshev2", parameters: {} }] },
  { label: "Elliptic band-pass", steps: [{ algorithm: "elliptic", parameters: {} }] },
  { label: "Causal Bessel low-pass 40 Hz", steps: [{ algorithm: "bessel", parameters: { band: "lowpass", high_hz: 40, mode: "causal" } }] },
  { label: "FIR low-pass 40 Hz", steps: [{ algorithm: "fir", parameters: { band: "lowpass", high_hz: 40, order: 200 } }] },
  {
    label: "Wavelet, sym8 SURE",
    steps: [
      {
        algorithm: "wavelet",
        parameters: { wavelet: "sym8", level: 8, threshold_rule: "sure", noise_estimate: "global", remove_approximation: true },
      },
    ],
  },
  {
    label: "RLS mains canceller",
    steps: [
      { algorithm: "rls", parameters: { length: 2 }, reference: { kind: "sinusoid", frequency_hz: 60 } },
    ],
  },
  {
    label: "NLMS mains canceller",
    steps: [
      { algorithm: "nlms", parameters: { length: 2, step_size: 0.01 }, reference: { kind: "sinusoid", frequency_hz: 60 } },
    ],
  },
  {
    label: "NLMS with simulated noise sensor",
    steps: [
      {
        algorithm: "nlms",
        parameters: { length: 16, step_size: 0.05 },
        reference: { kind: "simulated_sensor", sensor_noise_ratio: 0.1 },
      },
    ],
  },
  { label: "Quality-aware strategy", steps: [{ algorithm: "quality_aware", parameters: {} }] },
  { label: "Same steps everywhere (control)", steps: [{ algorithm: "quality_aware", parameters: { decision: "always" } }] },
];

/** Add a number to a label that is already taken, within the `most` characters that are allowed. */
export function uniqueLabel(label: string, taken: string[], most = 120): string {
  if (!taken.includes(label)) return label;
  for (let index = 2; ; index += 1) {
    const ending = ` (${index})`;
    const next = label.slice(0, most - ending.length).trimEnd() + ending;
    if (!taken.includes(next)) return next;
  }
}

export function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

/** Methods that can be sent to the backend: labels must be present and distinct. */
export function validLabels(methods: MethodConfig[]): boolean {
  const labels = methods.map((method) => method.label.trim());
  return labels.every(Boolean) && new Set(labels).size === labels.length;
}
