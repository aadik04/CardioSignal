import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Plotly from "plotly.js-dist-min";
import { beforeEach, expect, it, vi } from "vitest";
import { ComparisonTable } from "../components/ComparisonTable";
import { WorkspaceProvider } from "../hooks/useWorkspace";
import { catalogue, experiment, fakeBackend, recording } from "../test/backend";
import { renderApp } from "../test/render";
import type { ConditionSummary, ExperimentOverview, MetricInfo, Run, SummaryStatistics, SummaryView } from "../types/api";

const metric = (id: string, name: string, part: Partial<MetricInfo> = {}): MetricInfo => ({ id, name, unit: "signal", better: "lower", requires: "reference", formula: "x", meaning: "", caution: "", meaningful_zero: true, ...part });
const RMSE = metric("rmse", "RMSE");
const SNR = metric("snr_db", "SNR", { unit: "dB", better: "higher", meaningful_zero: false });
const statistics = (mean: number): SummaryStatistics => ({ n: 3, mean, sd: 0.1, ci_low: mean - 0.2, ci_high: mean + 0.2, median: mean, q1: mean - 0.05, q3: mean + 0.05, minimum: mean - 0.1, maximum: mean + 0.1 });

function condition(label: string, level: number, part: Partial<ConditionSummary> = {}): ConditionSummary {
  const row = (method: string, mean: number | null) => ({ method, runs: 3, failed: 0, without_value: mean === null ? 3 : 0, reasons: mean === null ? ["No annotated beats."] : [], summary: mean === null ? null : statistics(mean), values: mean === null ? [] : [{ unit: "r1", value: mean }], processing_class: "causal" as const, uses_privileged_reference: false });
  return { noise_label: label, condition: { label, types: ["emg"], target_snr_db: level, snr_definition: "power", series: "Muscle" }, category: "synthetic", unit: "recording", signal_unit: "mV", methods: [row("No processing", 0.5), row("Filter", null)], input: statistics(0.5), detector: null, comparisons: [], unavailable: null, window_snr_db: [level, level + 1], ...part };
}

const view = (info: MetricInfo, part: Partial<SummaryView> = {}): SummaryView => ({ metric: info, baseline: "No processing", confidence: 0.95, correction: "condition", conditions: [condition("emg 0", 0), condition("emg 6", 6)], notes: ["A note of the engine."], ...part });
const overview: ExperimentOverview = {
  metrics: [SNR, RMSE],
  conditions: view(RMSE).conditions.map((item) => ({ ...item.condition, category: item.category, window_snr_db: null })),
  recordings: [{ id: "a", name: "First", dataset: null, source: "a", contained_noise: null }, { id: "b", name: "Second", dataset: "mitdb", source: "b", contained_noise: null }],
  categories: catalogue.evidence_categories, default_baseline: "No processing", primary_metric: "rmse", signals_stored: true,
};
const run = (index: number, part: Partial<Run>): Run => ({ index, recording_id: "a", selection: { recording_id: "a", channel: 0, start_s: 0, end_s: 30 }, noise_label: "emg 0", seed: 1, method: "Filter", status: "completed", error: null, reference_kind: "synthetic_clean", input_metrics: {}, output_metrics: { rmse: 0.4 }, unavailable: {}, processing_class: "causal", uses_privileged_reference: false, warnings: [], input_digest: "0", output_digest: "0", elapsed_s: 0.001, ...part });

const urls: string[] = [];
beforeEach(() => {
  urls.length = 0;
  const methods = ["No processing", "Filter"].map((label) => ({ label, steps: [{ algorithm: "identity", parameters: {} }] }));
  fakeBackend({
    "GET /catalogue": { ...catalogue, metrics: [SNR, RMSE] },
    "GET /recordings": [recording("a"), recording("b")],
    "GET /experiments": [experiment("exp_1", { methods })],
    "GET /experiments/exp_1/overview": overview,
    "GET /experiments/exp_1/runs": [run(0, {}), run(1, { noise_label: "emg 6" }), run(2, { recording_id: "b" })],
    "GET /experiments/exp_1/summary": () => view(urls.at(-1)?.includes("metric=snr_db") ? SNR : RMSE),
    "GET /experiments/exp_1/table": [view(RMSE), view(SNR)],
  });
  const answer = globalThis.fetch;
  vi.stubGlobal("fetch", (input: string, options?: RequestInit) => {
    if (/summary|table/.test(input)) urls.push(decodeURIComponent(input.replaceAll("+", " ")));
    return answer(input, options);
  });
});

it("starts with the primary metric and shows what the evidence is", async () => {
  renderApp("/results/exp_1");
  expect(await screen.findByLabelText("Metric")).toHaveValue("rmse");
  expect(await screen.findByText("A note of the engine.")).toBeInTheDocument();
  expect(screen.getByText("Known exactly.", { exact: false })).toBeInTheDocument();
  expect(urls[0]).toContain("metric=rmse");
  expect(urls[0]).toContain("baseline=No processing");
  expect(screen.getAllByText("Unprocessed input").length).toBe(2);
  expect(screen.getByText("Missing values: No annotated beats.")).toBeInTheDocument();
});

it("restricts the statistics to what the filter selects", async () => {
  const user = userEvent.setup();
  renderApp("/results/exp_1");
  const levels = await screen.findByRole("group", { name: "Target SNR" });
  await user.click(within(levels).getByRole("button", { name: "6 dB" }));
  await waitFor(() => expect(urls.at(-1)).toContain("conditions=emg 6"));
  expect(urls.at(-1)).not.toContain("conditions=emg 0");
  await user.click(within(screen.getByRole("group", { name: "Dataset" })).getByRole("button", { name: "mitdb" }));
  await waitFor(() => expect(urls.at(-1)).toContain("recordings=b"));
  // The figure and the tables must show the same selection as the screen.
  expect(screen.getByRole("link", { name: "Publication figure" }).getAttribute("href")).toContain("recordings=b");

  await user.click(within(screen.getByRole("group", { name: "Recording" })).getByRole("button", { name: "First" }));
  expect(await screen.findByText("No runs match the filter")).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Reset" }));
  await user.click(screen.getByRole("button", { name: "All runs" }));
  expect(await screen.findByText("3 runs")).toBeInTheDocument();
  await user.click(within(screen.getByRole("group", { name: "Condition" })).getByRole("button", { name: "emg 6" }));
  expect(await screen.findByText("1 run")).toBeInTheDocument();
});

it("draws bars from zero and does not offer them where zero means nothing", async () => {
  const user = userEvent.setup();
  renderApp("/results/exp_1");
  await user.click(await screen.findByRole("button", { name: "Bars" }));
  await waitFor(() => {
    const [, data, layout] = vi.mocked(Plotly.react).mock.lastCall!;
    expect(data).toEqual(expect.arrayContaining([expect.objectContaining({ type: "bar", textposition: "none", y: [0.5, 0.5] })]));
    expect(layout?.yaxis?.range?.[0]).toBe(0);
  });
  await user.selectOptions(screen.getByLabelText("Metric"), "snr_db");
  await waitFor(() => expect(screen.queryByRole("button", { name: "Bars" })).not.toBeInTheDocument());
  expect(screen.getByText(/Bars are not offered/)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Over SNR" }));
  await waitFor(() => expect(vi.mocked(Plotly.react).mock.lastCall![1]).toEqual(expect.arrayContaining([expect.objectContaining({ name: "No processing", x: [0, 6] })])));
});

it("compares methods against several metrics and marks no winner", async () => {
  const user = userEvent.setup();
  renderApp("/results/exp_1");
  await user.click(await screen.findByRole("button", { name: "Methods and metrics" }));
  const table = await screen.findByRole("table");
  expect(within(table).getByRole("columnheader", { name: /RMSE/ })).toBeInTheDocument();
  expect(within(table).getAllByText("n/a")[0]).toHaveAttribute("title", "No annotated beats.");
  expect(screen.getByText(/No value is marked as best/)).toBeInTheDocument();
  expect(urls.at(-1)).toContain("metrics=rmse");
});

it("offers the package with signals only if they are stored", async () => {
  renderApp("/results/exp_1");
  expect(await screen.findByRole("link", { name: "Package with signals" })).toHaveAttribute("href", "/api/experiments/exp_1/package.zip?signals=true");
  expect(screen.getByRole("link", { name: "Design" })).toHaveAttribute("href", "/api/experiments/exp_1/design.json");
});

it("shows the detector's own errors next to beat metrics", async () => {
  const beats = metric("f1", "Beat F1", { better: "higher", unit: "", requires: "beats" as MetricInfo["requires"] });
  render(<WorkspaceProvider><ComparisonTable methods={["No processing", "Filter"]} analyses={[view(RMSE), view(beats, { conditions: [condition("emg 0", 0, { detector: statistics(0.97) }), condition("emg 6", 6, { detector: statistics(0.97) })] })]} /></WorkspaceProvider>);
  const rows = screen.getAllByRole("row", { name: /Detector on the clean reference/ });
  expect(rows).toHaveLength(2);
  expect(within(rows[0]!).getByText("0.9700")).toBeInTheDocument();
  expect(within(rows[0]!).getByText("n/a")).toHaveAttribute("title", "Applies to beat metrics only.");
});
