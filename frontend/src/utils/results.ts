import type { AnalysisOptions, ConditionSummary, ExperimentOverview, MetricInfo, Run, SummaryKind } from "../types/api";
import { unitLabel } from "./format";

/** Fewer values do not have meaningful quartiles, so only the values are drawn. */
export const BOX_MINIMUM = 5;

/** Chosen values of every filter. An empty list means no restriction. */
export interface ResultFilter {
  methods: string[];
  types: string[];
  levels: string[];
  conditions: string[];
  datasets: string[];
  recordings: string[];
}
export const NO_FILTER: ResultFilter = { methods: [], types: [], levels: [], conditions: [], datasets: [], recordings: [] };

export const NO_NOISE = "none";
export const NO_LEVEL = "none";
export const NO_DATASET = "none";
const CLEAN_LABEL = "No added noise";

export const levelKey = (level: number | null) => (level === null ? NO_LEVEL : String(level));
const allows = (chosen: string[], value: string) => chosen.length === 0 || chosen.includes(value);

export type Match = Required<Pick<AnalysisOptions, "methods" | "conditions" | "recordings">>;

/** Translate the filter into the selection of the backend, or `null` if nothing can match. */
export function applyFilter(overview: ExperimentOverview, filter: ResultFilter): Match | null {
  const conditions = overview.conditions
    .filter((item) => (item.types.length === 0 ? allows(filter.types, NO_NOISE) : filter.types.length === 0 || item.types.some((type) => filter.types.includes(type))))
    .filter((item) => allows(filter.levels, levelKey(item.target_snr_db)) && allows(filter.conditions, item.label));
  const recordings = overview.recordings.filter((item) => allows(filter.datasets, item.dataset ?? NO_DATASET) && allows(filter.recordings, item.id));
  if (conditions.length === 0 || recordings.length === 0) return null;
  const byCondition = filter.types.length + filter.levels.length + filter.conditions.length > 0;
  const byRecording = filter.datasets.length + filter.recordings.length > 0;
  return {
    methods: filter.methods.length > 0 ? filter.methods : null,
    conditions: byCondition ? [...new Set(conditions.map((item) => item.label))] : null,
    recordings: byRecording ? [...new Set(recordings.map((item) => item.id))] : null,
  };
}

/** Condition of a run under the name that the summaries use. */
export function conditionLabel(run: Run, overview: ExperimentOverview): string {
  if (run.noise_label !== CLEAN_LABEL) return run.noise_label;
  return overview.recordings.find((item) => item.id === run.recording_id)?.contained_noise ?? run.noise_label;
}

export function matches(run: Run, overview: ExperimentOverview, match: Match): boolean {
  return (
    (match.methods?.includes(run.method) ?? true) &&
    (match.conditions?.includes(conditionLabel(run, overview)) ?? true) &&
    (match.recordings?.includes(run.recording_id) ?? true)
  );
}

export interface ChartGroup {
  category: string;
  unit: string;
  conditions: ConditionSummary[];
}

/** Conditions that may share an axis: same category of evidence and same unit. */
export function chartGroups(conditions: ConditionSummary[], metric: MetricInfo): ChartGroup[] {
  const groups = new Map<string, ChartGroup>();
  for (const item of conditions) {
    if (!item.methods.some((method) => method.summary)) continue;
    const signalUnit = item.signal_unit && item.signal_unit !== "unknown" ? item.signal_unit : "signal unit";
    const unit = unitLabel(metric.unit, signalUnit);
    const key = JSON.stringify([item.category, unit]);
    const group = groups.get(key) ?? { category: item.category, unit, conditions: [] };
    group.conditions.push(item);
    groups.set(key, group);
  }
  return [...groups.values()];
}

export interface ChartPanel {
  title: string;
  conditions: ConditionSummary[];
}

/** One panel per series of conditions that differ only in their target SNR. */
export function linePanels(conditions: ConditionSummary[]): ChartPanel[] {
  const series = new Map<string, ConditionSummary[]>();
  for (const item of conditions) {
    const name = item.condition.series;
    if (name !== null) series.set(name, [...(series.get(name) ?? []), item]);
  }
  return [...series]
    .filter(([, items]) => items.length > 1)
    .map(([title, items]) => ({ title, conditions: items.toSorted((a, b) => (a.condition.target_snr_db ?? 0) - (b.condition.target_snr_db ?? 0)) }));
}

/** One panel per input level, because noise types can only be compared at equal levels. */
export function typePanels(conditions: ConditionSummary[]): ChartPanel[] {
  const levels = new Map<string, ConditionSummary[]>();
  for (const item of conditions) {
    const { types, target_snr_db, snr_definition } = item.condition;
    if (types.length === 0 || target_snr_db === null) continue;
    const title = `Input at ${target_snr_db} dB SNR${snr_definition === "qrs_amplitude" ? " (QRS amplitude)" : ""}`;
    levels.set(title, [...(levels.get(title) ?? []), item]);
  }
  return [...levels].filter(([, items]) => new Set(items.map((item) => item.condition.types.join("+"))).size > 1).map(([title, items]) => ({ title, conditions: items }));
}

/** Kinds of chart that are meaningful for these values. */
export function chartKinds(groups: ChartGroup[], metric: MetricInfo): { value: SummaryKind; label: string }[] {
  const kinds: { value: SummaryKind; label: string; possible: boolean }[] = [
    { value: "points", label: "Means", possible: true },
    { value: "bars", label: "Bars", possible: metric.meaningful_zero },
    { value: "box", label: "Box plot", possible: true },
    { value: "lines", label: "Over SNR", possible: groups.some((group) => linePanels(group.conditions).length > 0) },
    { value: "types", label: "By noise type", possible: groups.some((group) => typePanels(group.conditions).length > 0) },
  ];
  return kinds.filter((kind) => kind.possible).map(({ value, label }) => ({ value, label }));
}
