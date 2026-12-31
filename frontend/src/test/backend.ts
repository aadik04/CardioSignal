import { vi } from "vitest";
import type { Catalogue, ConditionView, Experiment, ExperimentConfig, Health, ParameterSpec, Project, Recording, TechnicalDoc, TraceData } from "../types/api";
import { DEFAULT_EVALUATION, DEFAULT_NOISE, METHOD_PRESETS } from "../utils/defaults";

/** Typed fixtures and a fake backend that answers at the level of `fetch`. */

export function spec(part: Partial<ParameterSpec> & Pick<ParameterSpec, "name" | "kind" | "default">): ParameterSpec {
  return {
    label: part.name,
    description: `Meaning of ${part.name}`,
    unit: "",
    minimum: null,
    maximum: null,
    exclusive_minimum: false,
    exclusive_maximum: false,
    choices: [],
    nullable: false,
    visible_when: {},
    group: "",
    ...part,
  };
}

const documentation: TechnicalDoc = {
  principle: "Principle",
  formula: "y = x",
  inputs: "A signal",
  assumptions: [],
  limitations: ["A limitation"],
  implementation: "SciPy",
  references: [],
  properties: [],
};

export const catalogue: Catalogue = {
  algorithms: [
    { id: "identity", name: "No processing (control)", category: "Control", version: "1.0", requires_reference: false, optional_reference: false, linear: true, superseded_by: [], parameters: [], documentation },
    {
      id: "butterworth",
      name: "Butterworth filter",
      category: "Fixed",
      version: "1.0",
      requires_reference: false, optional_reference: false, linear: true, superseded_by: [],
      parameters: [spec({ name: "order", label: "Order", kind: "int", default: 4, minimum: 1, maximum: 10 })],
      documentation,
    },
    { id: "notch", name: "Notch filter", category: "Fixed", version: "1.0", requires_reference: false, optional_reference: false, linear: true, superseded_by: [], parameters: [], documentation },
  ],
  noise_models: ["baseline_wander", "powerline", "emg"].map((id) => ({ id, name: id, version: "1.0", parameters: [], documentation })),
  metrics: [],
  quality_features: [],
  quality_score: { combine: "mean", components: [{ feature: "baseline_ratio", good: 0, poor: 2, weight: 1 }] },
  adaptive_references: {},
  synthetic_parameters: [spec({ name: "duration_s", label: "Duration", unit: "s", kind: "float", default: 60, minimum: 1, maximum: 3600 })],
  reference_kinds: {},
  evidence_categories: {
    synthetic: { number: 1, name: "Synthetic signal", explanation: "Known exactly." },
    controlled: { number: 2, name: "Real recording with added noise", explanation: "Not free of noise." },
  },
  datasets: [],
};

export const project: Project = {
  revision: 1,
  created_at: "2026-01-01T12:00:00+00:00",
  name: "CardioSignal",
  description: "Description",
  research_question: "Which method preserves the waveform?",
  hypothesis: "An assumption to test",
  notes: "",
};

export const health: Health = { status: "ok", version: "0.1.0", environment: { python: "3.15" }, plugins: [], data_folder: "/data" };

export function recording(id: string, part: Partial<Recording> = {}): Recording {
  return {
    id,
    name: `Recording ${id}`,
    created_at: "2026-01-01T12:00:00+00:00",
    digest: "0",
    origin: "synthetic",
    source_format: "generator",
    dataset: null,
    fs: 360,
    nyquist_hz: 180,
    n_samples: 21600,
    duration_s: 60,
    start_time_s: 0,
    has_ground_truth: false,
    is_processed: false,
    warnings: [],
    channels: [{ index: 0, name: "ECG", unit: "mV", minimum: -1, maximum: 1, mean: 0, sd: 0.2, missing_samples: 0, gaps: 0 }],
    annotations: null,
    metadata: {},
    provenance: [],
    sources: [],
    ...part,
  };
}

export function experiment(id: string, config: Partial<ExperimentConfig> = {}, part: Partial<Experiment> = {}): Experiment {
  return {
    id,
    name: config.name ?? "Experiment",
    description: "",
    created_at: "2026-01-01T12:00:00+00:00",
    started_at: null,
    finished_at: null,
    status: "completed",
    error: null,
    parent_id: null,
    config: {
      name: "Experiment",
      description: "",
      recordings: [{ recording_id: "a", channel: 0, start_s: 0, end_s: 30 }],
      noise_conditions: [DEFAULT_NOISE],
      include_clean_condition: false,
      seeds: [1],
      methods: [METHOD_PRESETS[0]!],
      evaluation: DEFAULT_EVALUATION,
      ...config,
    },
    config_digest: "0",
    environment: {},
    total_runs: 1,
    finished_runs: 1,
    failed_runs: 0,
    ...part,
  };
}

export function trace(): TraceData {
  return { t: [0, 1], y: [0, 1], decimated: false, total_samples: 2 };
}

export function condition(part: Partial<ConditionView> = {}): ConditionView {
  return {
    recording_id: "a",
    recording_name: "Recording a",
    origin: "synthetic",
    channel: 0,
    unit: "mV",
    fs: 360,
    segment_s: [0, 30],
    noise_label: "No added noise",
    seed: 1,
    reference_kind: "synthetic_clean",
    reference_explanation: "The clean signal is known exactly.",
    notes: [],
    signal: trace(),
    signal_psd: { f: [0, 1], p: [1, 1], settings: {} },
    reference: trace(),
    reference_psd: { f: [0, 1], p: [1, 1], settings: {} },
    noise: null,
    beats_s: null,
    ...part,
  };
}

export interface Call {
  method: string;
  path: string;
  body: unknown;
}
type Answer = unknown | ((call: Call) => unknown);

/** An answer with an error status, as the backend sends it. */
export class Problem {
  constructor(
    readonly status: number,
    readonly message: string,
  ) {}
}

/** Replace `fetch`. Keys are "METHOD /path"; unknown addresses answer 404. */
export function fakeBackend(answers: Record<string, Answer> = {}): Call[] {
  const calls: Call[] = [];
  const all: Record<string, Answer> = {
    "GET /health": health,
    "GET /catalogue": catalogue,
    "GET /project": project,
    "GET /recordings": [],
    "GET /experiments": [],
    "GET /designs": [],
    "POST /experiments/review": { runs: 1, stored_bytes: 0, sources: 1, remarks: [] },
    ...answers,
  };
  vi.stubGlobal("fetch", async (input: string, options: RequestInit = {}) => {
    const path = input.replace(/^\/api/, "").split("?")[0]!;
    const method = options.method ?? "GET";
    const call = { method, path, body: typeof options.body === "string" ? JSON.parse(options.body) : options.body };
    calls.push(call);
    const answer = all[`${method} ${path}`] ?? new Problem(404, "Not found.");
    const result = typeof answer === "function" ? (answer as (call: Call) => unknown)(call) : answer;
    return result instanceof Problem
      ? new Response(JSON.stringify({ error: { code: "test", message: result.message } }), { status: result.status })
      : new Response(JSON.stringify(result), { status: 200 });
  });
  return calls;
}
