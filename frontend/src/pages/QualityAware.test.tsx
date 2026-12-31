import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import Plotly from "plotly.js-dist-min";
import { describe, expect, it, vi } from "vitest";
import { catalogue, condition, fakeBackend, recording, trace, type Call } from "../test/backend";
import { renderApp } from "../test/render";
import type { Catalogue, CompletedMethod, DecisionRecord, QualityFeatureInfo, QualityView } from "../types/api";

const feature = (id: string, name: string): QualityFeatureInfo => ({ id, name, unit: "", formula: "x", meaning: `Meaning of ${id}`, detects: `${id} detects drift`, limitation: `${id} misses noise`, parameters: "Low-pass at 0.5 Hz", minimum_window_s: 0 });

const full: Catalogue = {
  ...catalogue,
  algorithms: [
    ...catalogue.algorithms,
    ...["rls", "nlms"].map((id) => ({ ...catalogue.algorithms[0]!, id, name: id.toUpperCase(), category: "Adaptive", requires_reference: true })),
    { ...catalogue.algorithms[0]!, id: "quality_aware", name: "Quality-aware strategy", category: "Quality-aware", optional_reference: true },
  ],
  quality_features: [feature("baseline_ratio", "Relative baseline drift"), feature("broadband_ratio", "Broadband share"), feature("high_frequency_ratio", "High-frequency share")],
  quality_score: { combine: "mean", components: [{ feature: "baseline_ratio", good: 0, poor: 2, weight: 1 }, { feature: "broadband_ratio", good: 0, poor: 0.02, weight: 1 }] },
  adaptive_references: { sinusoid: { name: "Sinusoid", source: "Computed", setup: "Generated. It needs no sensor.", assumptions: ["The frequency is right."] } },
};

const RECORD: DecisionRecord = {
  mode: "rules",
  overlap_s: 2,
  rules: [{ id: "mains", finding: "Narrow line at the mains frequency", action: "notch", consequence: "notch filter", kind: "process", conditions: [{ feature: "mains_excess_db", name: "Mains excess", unit: "dB", above: 16 }] }],
  segments: [
    { start_s: 0, end_s: 8, findings: [], undecided: [], actions: [], reasons: ["No limit is exceeded, so the segment is left as it is."], before: { mains_excess_db: 2 }, after: { mains_excess_db: 2 }, change_rms: 0 },
    { start_s: 6, end_s: 14, findings: ["mains"], undecided: [], actions: ["notch"], reasons: ["Mains excess 30 dB > 16 dB: notch filter"], before: { mains_excess_db: 30 }, after: { mains_excess_db: -12.5 }, change_rms: 0.14 },
  ],
  reference: { used: false, reason: "No reference input was supplied.", examination: null },
};

const METHOD: CompletedMethod = {
  label: "Quality-aware strategy",
  status: "completed",
  output: trace(),
  output_psd: { f: [0, 1], p: [1, 1], settings: {} },
  removed: trace(),
  residual: null,
  traces: {},
  processing_class: "offline_block",
  uses_privileged_reference: false,
  settling_s: 0,
  elapsed_s: 0.03,
  steps: [{ algorithm: "quality_aware", name: "Quality-aware strategy", version: "1.0", parameters: {}, processing_class: "offline_block", diagnostics: { segments: 2, decisions: RECORD }, delay_samples: 0, transient_s: 0, reference: null, elapsed_s: 0.03 }],
  warnings: [],
  input_metrics: {},
  output_metrics: {},
  unavailable: {},
  beat_counts: null,
  band_powers: [],
  evaluation_window_s: [1, 29],
  error_breakdown: null,
  average_beat: null,
};

const base = { "GET /catalogue": full, "GET /recordings": [recording("a")] };

describe("Quality-aware strategy", () => {
  it("shows what was decided for every segment and why", async () => {
    fakeBackend({ ...base, "POST /analysis/preview": { condition: condition({ segment_s: [100, 130] }), methods: [METHOD] } });
    renderApp("/adaptive");
    await userEvent.click(await screen.findByRole("button", { name: "Decisions" }));
    const log = screen.getByRole("region", { name: "Decisions of Quality-aware strategy" });
    expect(log).toHaveTextContent("1 of 2 segments processed");
    expect(log).toHaveTextContent("No reference input was supplied.");
    const [, first, second] = within(log).getAllByRole("row").filter((row) => /Segment|–/.test(row.textContent ?? ""));
    expect(first).toHaveTextContent("100.0–108.0");
    expect(first).toHaveTextContent("left as it is");
    expect(second).toHaveTextContent("Narrow line at the mains frequency");
    expect(second).toHaveTextContent("30 dB > 16 dB");
    expect(within(second!).getByText("notch")).toBeInTheDocument();
  });

  it("shows the decisions of a saved recording as a table", async () => {
    const processing = {
      method: { label: "Quality-aware strategy", steps: [] }, processing_class: "offline_block", steps: METHOD.steps, selection: { recording_id: "a", channel: 0, start_s: 0, end_s: 30 }, noise: null, seed: null,
      source_recording_id: "a", source_name: "A", warnings: [], environment: {}, engine_version: "0.7.0",
      evaluation: { reference_kind: "none", window_s: [1, 29], input_metrics: {}, output_metrics: {}, unavailable: {} },
    };
    fakeBackend({ "GET /recordings": [recording("p", { is_processed: true, metadata: { processing } })], "GET /catalogue": full });
    renderApp("/signals");
    await userEvent.click(await screen.findByText("Step 1: Quality-aware strategy"));
    expect(screen.getByText("30 dB > 16 dB", { exact: false })).toBeInTheDocument();
    expect(screen.queryByText("decisions")).not.toBeInTheDocument();
  });

  it("does not repeat the decisions in the list of diagnostics", async () => {
    fakeBackend({ ...base, "POST /analysis/preview": { condition: condition(), methods: [METHOD] } });
    renderApp("/adaptive");
    await userEvent.click(await screen.findByText("Steps and diagnostics"));
    expect(screen.getByText("segments")).toBeInTheDocument();
    expect(screen.queryByText("decisions")).not.toBeInTheDocument();
  });

  it("treats its reference as optional and an adaptive filter's as required", async () => {
    fakeBackend({ ...base, "POST /analysis/preview": { condition: condition(), methods: [METHOD] } });
    renderApp("/adaptive");
    await userEvent.click(await screen.findByRole("button", { name: "Quality-aware strategy" }));
    expect(screen.getByText(/^Optional\. A reference is examined/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "RLS mains canceller" }));
    expect(screen.getByText("Generated. It needs no sensor.")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Reference input"), "none");
    expect(screen.getByText(/cannot run without a reference/)).toBeInTheDocument();
  });
});

describe("Signal quality", () => {
  const answer = (call: Call): QualityView => {
    const { score } = call.body as { score: unknown };
    return {
      condition: condition(),
      windows: [{ start_s: 0, end_s: 5, features: { baseline_ratio: 0.5, broadband_ratio: 0.02, high_frequency_ratio: 0.1 }, noise_free: false, flagged: null, score: score ? { value: 0.375, qualities: { baseline_ratio: 0.75, broadband_ratio: 0 }, weakest: "broadband_ratio", missing: [] } : null }],
      screening: null,
      score_screening: null,
      confusion: null,
      cautions: [],
    };
  };

  it("explains what an indicator can and cannot detect", async () => {
    fakeBackend({ ...base, "POST /analysis/quality": answer });
    renderApp("/quality");
    expect(await screen.findByText("high_frequency_ratio detects drift")).toBeInTheDocument();
    expect(screen.getByText("high_frequency_ratio misses noise")).toBeInTheDocument();
    expect(screen.getByText("Low-pass at 0.5 Hz")).toBeInTheDocument();
  });

  it("draws the limit of every rule for the indicator", async () => {
    fakeBackend({ ...base, "POST /analysis/quality": answer });
    renderApp("/quality");
    await screen.findByText("high_frequency_ratio detects drift");
    await userEvent.click(screen.getByRole("button", { name: "Add rule" }));
    await userEvent.click(screen.getByRole("button", { name: "Add rule" }));
    for (const [index, value] of ["0.2", "0.6"].entries())
      fireEvent.change(screen.getAllByLabelText(/^Threshold/)[index]!, { target: { value } });
    await waitFor(() => {
      const drawn = vi.mocked(Plotly.react).mock.lastCall![2]!.shapes!.map((shape) => shape.y0);
      expect(drawn).toEqual([0.2, 0.6]);
    });
  });

  it("offers a score with visible components and a warning", async () => {
    const calls = fakeBackend({ ...base, "POST /analysis/quality": answer });
    renderApp("/quality");
    await screen.findByText("high_frequency_ratio detects drift");
    expect(screen.queryByText(/not a validated quality index/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Compute a combined score"));
    expect(await screen.findByText(/not a validated quality index/)).toBeInTheDocument();
    expect(calls.at(-1)!.body).toMatchObject({ score: full.quality_score });
    expect(screen.getByText(/^0\.375/)).toBeInTheDocument();
    expect(screen.getByText(/^0\.75/)).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("Combine by"), "lowest");
    await waitFor(() => expect(calls.at(-1)!.body).toMatchObject({ score: { combine: "lowest" } }));
  });

  it("highlights every component that shares the lowest quality, on a scale from 0 to 1", async () => {
    const tied = (call: Call): QualityView => {
      const view = answer(call);
      const qualities = { baseline_ratio: 0, broadband_ratio: 0 };
      return { ...view, windows: view.windows.map((window) => ({ ...window, score: { value: 0, qualities, weakest: "baseline_ratio", missing: [] } })) };
    };
    fakeBackend({ ...base, "POST /analysis/quality": tied });
    renderApp("/quality");
    await userEvent.click(await screen.findByLabelText("Compute a combined score"));
    const panel = (await screen.findByRole("heading", { name: "Combined score", level: 2 })).closest("section")!;
    expect(panel).toBeInTheDocument();
    await screen.findByText(/not a validated quality index/);
    const row = within(screen.getByText("The weakest are highlighted.", { exact: false }).closest("section")!).getAllByRole("row")[1]!;
    expect(within(row).getAllByRole("cell").slice(2).map((cell) => cell.className.includes("text-warn"))).toEqual([true, true]);
    const score = vi.mocked(Plotly.react).mock.calls.filter(([, , layout]) => JSON.stringify(layout?.yaxis?.title).includes("Score")).at(-1)!;
    expect(score[2]!.yaxis!.range).toEqual([-0.05, 1.05]);
  });
});
