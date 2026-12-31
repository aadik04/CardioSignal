import type {
  AnalysisOptions,
  Catalogue,
  DesignReview,
  EvaluationConfig,
  Experiment,
  ExperimentConfig,
  ExperimentOverview,
  Health,
  MethodConfig,
  NoiseConfig,
  Parameters,
  PreviewView,
  Project,
  QualityRule,
  QualityView,
  Recording,
  ResponseView,
  Run,
  SavedDesign,
  ScoreConfig,
  Selection,
  SignalComponent,
  SignalView,
  SpectrumView,
  SummaryKind,
  SummaryView,
  Verification,
} from "../types/api";

/** An error with a message written for the researcher. */
export class ApiError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, options);
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw new ApiError("The backend cannot be reached. Start it and try again.", "offline", 0);
  }
  if (response.status === 204) return undefined as T;
  const text = await response.text();
  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    // The development proxy answers with an empty 500 or 502 when the backend is not running.
    // Any other text comes from a backend that is running.
    throw response.ok || text.trim()
      ? new ApiError(`The backend sent an unreadable answer (status ${response.status}).`, "bad_response", response.status)
      : new ApiError("The backend cannot be reached. Start it and try again.", "offline", response.status);
  }
  if (!response.ok) {
    const error = (body as { error?: { code: string; message: string } }).error;
    throw new ApiError(
      error?.message ?? `The request failed with status ${response.status}.`,
      error?.code ?? "unknown",
      response.status,
    );
  }
  return body as T;
}

function post<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  return request<T>(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
}

type QueryValues = Record<string, string | number | boolean | string[] | null | undefined>;

/** Build a query string, leaving out empty values. */
export function query(values: QueryValues): string {
  const search = new URLSearchParams();
  for (const [name, value] of Object.entries(values)) {
    if (value === null || value === undefined) continue;
    if (Array.isArray(value)) value.forEach((item) => search.append(name, item));
    else search.append(name, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export interface ViewRange {
  start_s?: number | null;
  end_s?: number | null;
  max_points?: number;
  spectrograms?: boolean;
}

export interface PreviewBody {
  selection: Selection;
  noise: NoiseConfig | null;
  seed: number;
  methods: MethodConfig[];
  evaluation?: EvaluationConfig;
  view?: ViewRange;
}

export const api = {
  health: (signal?: AbortSignal) => request<Health>("/health", { signal }),
  catalogue: () => request<Catalogue>("/catalogue"),
  project: () => request<Project>("/project"),
  projectHistory: () => request<Project[]>("/project/history"),
  saveProject: (text: Omit<Project, "revision" | "created_at">) =>
    request<Project>("/project", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(text),
    }),
  documents: () => request<{ slug: string; title: string }[]>("/documentation"),
  document: (slug: string) =>
    request<{ slug: string; title: string; content: string }>(`/documentation/${encodeURIComponent(slug)}`),

  recordings: () => request<Recording[]>("/recordings"),
  createSynthetic: (parameters: Parameters, name: string | null) =>
    post<Recording>("/recordings/synthetic", { parameters, name }),
  createNoisy: (body: { selection: Selection; noise: NoiseConfig; seed: number; name: string | null }) =>
    post<Recording>("/recordings/noisy", body),
  createProcessed: (body: { selection: Selection; method: MethodConfig; noise: NoiseConfig | null; seed: number; evaluation: EvaluationConfig; name: string | null }) =>
    post<Recording>("/recordings/processed", body),
  importCsv: (file: File, options: { fs: string; time_unit: string; units: string }) => {
    const form = new FormData();
    form.append("file", file);
    for (const [name, value] of Object.entries(options)) if (value.trim()) form.append(name, value.trim());
    return request<Recording>("/recordings/csv", { method: "POST", body: form });
  },
  importWfdb: (files: File[]) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file));
    return request<Recording[]>("/recordings/wfdb", { method: "POST", body: form });
  },
  browseFolder: (directory: string) =>
    post<{ directory: string; records: string[] }>("/recordings/wfdb/browse", { directory }),
  importFromFolder: (directory: string, record: string, dataset: string | null) =>
    post<Recording>("/recordings/wfdb/import-path", { directory, record, dataset }),
  deleteRecording: (id: string) => request<void>(`/recordings/${id}`, { method: "DELETE" }),
  signal: (id: string, channel: number, component: SignalComponent, range: ViewRange, signal?: AbortSignal) =>
    request<SignalView>(`/recordings/${id}/signal${query({ channel, component, ...range })}`, { signal }),
  segmentUrl: (id: string, start_s: number, end_s: number | null) =>
    `/api/recordings/${id}/export${query({ start_s, end_s })}`,
  metadataUrl: (id: string) => `/api/recordings/${id}/export/metadata`,

  spectrum: (
    body: { selection: Selection; welch_segment_s: number; spectrogram_window_s: number; window: string },
    signal?: AbortSignal,
  ) => post<SpectrumView>("/analysis/spectrum", body, signal),
  preview: (body: PreviewBody, signal?: AbortSignal) => post<PreviewView>("/analysis/preview", body, signal),
  response: (fs: number, methods: MethodConfig[], signal?: AbortSignal) =>
    post<ResponseView[]>("/analysis/response", { fs, methods }, signal),
  quality: (
    body: {
      selection: Selection;
      noise: NoiseConfig | null;
      seed: number;
      config: { window_s: number; step_s: number; mains_hz: number };
      score: ScoreConfig | null;
      rules: QualityRule[];
      snr_threshold_db: number | null;
    },
    signal?: AbortSignal,
  ) => post<QualityView>("/analysis/quality", body, signal),

  experiments: (signal?: AbortSignal) => request<Experiment[]>("/experiments", { signal }),
  submitExperiment: (config: ExperimentConfig) => post<Experiment>("/experiments", config),
  repeatExperiment: (id: string) => post<Experiment>(`/experiments/${id}/repeat`),
  cancelExperiment: (id: string) => post<Experiment>(`/experiments/${id}/cancel`),
  runs: (id: string) => request<Run[]>(`/experiments/${id}/runs`),
  verification: (id: string) => request<Verification>(`/experiments/${id}/verification`),
  reviewDesign: (config: ExperimentConfig, signal?: AbortSignal) => post<DesignReview>("/experiments/review", config, signal),
  overview: (id: string) => request<ExperimentOverview>(`/experiments/${id}/overview`),
  summary: (id: string, metric: string, options: AnalysisOptions, signal?: AbortSignal) =>
    request<SummaryView>(`/experiments/${id}/summary${query({ metric, ...options })}`, { signal }),
  table: (id: string, metrics: string[], options: AnalysisOptions, signal?: AbortSignal) =>
    request<SummaryView[]>(`/experiments/${id}/table${query({ metrics, ...options })}`, { signal }),
  tableUrl: (id: string, kind: "summary" | "comparisons", metrics: string[], options: AnalysisOptions) =>
    `/api/experiments/${id}/tables/${kind}.csv${query({ metrics, ...options })}`,
  summaryFigureUrl: (id: string, metric: string, kind: SummaryKind, format: string, options: AnalysisOptions) =>
    `/api/experiments/${id}/summary/figure${query({ metric, kind, format, ...options })}`,
  packageUrl: (id: string, signals: boolean) => `/api/experiments/${id}/package.zip${query({ signals })}`,
  experimentDesignUrl: (id: string) => `/api/experiments/${id}/design.json`,

  designs: (signal?: AbortSignal) => request<SavedDesign[]>("/designs", { signal }),
  saveDesign: (config: ExperimentConfig, id: string | null = null) =>
    id === null
      ? post<SavedDesign>("/designs", config)
      : request<SavedDesign>(`/designs/${id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(config) }),
  deleteDesign: (id: string) => request<void>(`/designs/${id}`, { method: "DELETE" }),
  readDesign: (document: unknown) => post<ExperimentConfig>("/designs/read", { document }),
  designUrl: (id: string) => `/api/designs/${id}/design.json`,

  comparison: (id: string, run_index: number, methods: string[], range: ViewRange, signal?: AbortSignal) =>
    request<PreviewView>(`/experiments/${id}/comparison${query({ run_index, methods, ...range })}`, { signal }),
  exportUrl: (id: string, kind: "csv" | "json") => `/api/experiments/${id}/export.${kind}`,
  signalsUrl: (id: string, run: number) => `/api/experiments/${id}/runs/${run}/signals.npz`,
  figureUrl: (id: string, run: number, format: string, range: ViewRange) =>
    `/api/experiments/${id}/runs/${run}/figure${query({ format, start_s: range.start_s, end_s: range.end_s })}`,
};
