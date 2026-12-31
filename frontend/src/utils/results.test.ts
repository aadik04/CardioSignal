import { describe, expect, it } from "vitest";
import { sharedRange } from "../charts/SummaryChart";
import type { ConditionSummary, ExperimentOverview, MetricInfo, Run } from "../types/api";
import { applyFilter, chartGroups, chartKinds, conditionLabel, linePanels, matches, NO_DATASET, NO_FILTER, NO_NOISE, typePanels } from "./results";

const metric: MetricInfo = { id: "rmse", name: "RMSE", unit: "signal", better: "lower", requires: "reference", formula: "", meaning: "", caution: "", meaningful_zero: true };

function info(label: string, types: string[], level: number | null, series: string | null = null) {
  return { label, types, target_snr_db: level, snr_definition: level === null ? null : ("power" as const), series };
}

function group(label: string, types: string[], level: number | null, part: Partial<ConditionSummary> = {}, mean = 2): ConditionSummary {
  const summary = { n: 2, mean, sd: 1, ci_low: mean - 1, ci_high: mean + 1, median: mean, q1: mean, q3: mean, minimum: mean, maximum: mean };
  return {
    noise_label: label, condition: info(label, types, level, types.join("+") || null), category: "synthetic", unit: "recording", signal_unit: "mV",
    methods: [{ method: "A", runs: 2, failed: 0, without_value: 0, reasons: [], summary, values: [{ unit: "x", value: 1.5 }, { unit: "y", value: 2.5 }], processing_class: "causal", uses_privileged_reference: false }],
    input: null, detector: null, comparisons: [], unavailable: null, window_snr_db: null, ...part,
  };
}

const overview: ExperimentOverview = {
  metrics: [metric],
  conditions: [
    { ...info("No added noise", [], null), category: "synthetic", window_snr_db: null },
    { ...info("emg 0", ["emg"], 0), category: "synthetic", window_snr_db: null },
    { ...info("mix 6", ["emg", "powerline"], 6), category: "synthetic", window_snr_db: null },
    { ...info("NSTDB 24", ["recorded"], 24), category: "controlled", window_snr_db: null },
  ],
  recordings: [
    { id: "a", name: "a", dataset: null, source: "a", contained_noise: null },
    { id: "b", name: "b", dataset: "nstdb", source: "b", contained_noise: "NSTDB 24" },
  ],
  categories: {}, default_baseline: "A", primary_metric: null, signals_stored: true,
};
const run = (recording_id: string, noise_label: string, method = "A") => ({ recording_id, noise_label, method }) as Run;

describe("filter", () => {
  it("selects everything without a choice", () => expect(applyFilter(overview, NO_FILTER)).toEqual({ methods: null, conditions: null, recordings: null }));

  it.each([
    [{ types: ["emg"] }, ["emg 0", "mix 6"]],
    [{ types: [NO_NOISE] }, ["No added noise"]],
    [{ levels: ["0", "24"] }, ["emg 0", "NSTDB 24"]],
    [{ types: ["emg"], levels: ["6"] }, ["mix 6"]],
  ])("translates %j into conditions", (part, expected) => expect(applyFilter(overview, { ...NO_FILTER, ...part })?.conditions).toEqual(expected));

  it("never turns an empty match into everything", () => {
    expect(applyFilter(overview, { ...NO_FILTER, types: ["powerline"], levels: ["0"] })).toBeNull();
    expect(applyFilter(overview, { ...NO_FILTER, datasets: [NO_DATASET], recordings: ["b"] })).toBeNull();
  });

  it("uses the name of noise that came with a recording", () => {
    expect(conditionLabel(run("b", "No added noise"), overview)).toBe("NSTDB 24");
    expect(conditionLabel(run("a", "No added noise"), overview)).toBe("No added noise");
    const match = applyFilter(overview, { ...NO_FILTER, levels: ["24"] })!;
    expect([run("a", "No added noise"), run("b", "No added noise"), run("b", "emg 0")].map((item) => matches(item, overview, match))).toEqual([false, true, false]);
  });
});

describe("charts", () => {
  it("never puts different units or categories on one axis", () => {
    const conditions = [group("1", ["emg"], 0), group("2", ["emg"], 0, { signal_unit: "uV" }), group("3", ["emg"], 0, { category: "controlled" }), group("4", ["emg"], 6)];
    expect(chartGroups(conditions, metric).map((item) => [item.category, item.unit, item.conditions.length])).toEqual([["synthetic", "mV", 2], ["synthetic", "uV", 1], ["controlled", "mV", 1]]);
    expect(chartGroups(conditions, { ...metric, unit: "dB" })).toHaveLength(2);
  });

  it("orders a line by level and leaves single conditions out", () => {
    const panels = linePanels([group("b", ["emg"], 12), group("a", ["emg"], -6), group("c", ["powerline"], 0)]);
    expect(panels.map((panel) => panel.conditions.map((item) => item.condition.target_snr_db))).toEqual([[-6, 12]]);
  });

  it("compares noise types at equal levels only", () => {
    const panels = typePanels([group("a", ["emg"], 0), group("b", ["powerline"], 0), group("c", ["powerline"], 6), group("d", [], null)]);
    expect(panels).toHaveLength(1);
    expect(panels[0]!.conditions.map((item) => item.noise_label)).toEqual(["a", "b"]);
  });

  it("offers bars only where zero means none", () => {
    const groups = chartGroups([group("a", ["emg"], 0)], metric);
    expect(chartKinds(groups, metric).map((item) => item.value)).toEqual(["points", "bars", "box"]);
    expect(chartKinds(groups, { ...metric, meaningful_zero: false }).map((item) => item.value)).toEqual(["points", "box"]);
  });

  it("shares one range that starts bars at zero", () => {
    const conditions = [group("a", ["emg"], 0, {}, 2), group("b", ["emg"], 0, {}, 10)];
    const [low, high] = sharedRange(conditions, "points");
    expect(low).toBeLessThan(1);
    expect(high).toBeGreaterThan(11);
    expect(sharedRange(conditions, "bars")[0]).toBe(0);
  });
});
