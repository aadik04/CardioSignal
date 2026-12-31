import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { catalogue, condition, experiment, fakeBackend, Problem, recording, spec, type Call } from "../test/backend";
import { renderApp } from "../test/render";
import type { Catalogue, ExperimentConfig, MethodConfig, MetricInfo, NoiseConfig, Recording } from "../types/api";
import { DEFAULT_NOISE, METHOD_PRESETS } from "../utils/defaults";

/** Situations that once showed something wrong, stale or confusing. */

const rich: Catalogue = {
  ...catalogue,
  algorithms: [
    ...catalogue.algorithms,
    { ...catalogue.algorithms[1]!, id: "iir", name: "Combined filters", superseded_by: ["butterworth"] },
  ],
  noise_models: [
    ...["baseline_wander", "powerline", "emg"].map((id) => ({ ...catalogue.noise_models[0]!, id, name: id, parameters: [spec({ name: "low_hz", label: `Lowest frequency of ${id}`, kind: "float", default: 20 })] })),
    { ...catalogue.noise_models[0]!, id: "recorded", name: "Recorded noise" },
  ],
};
const store = (name: string, value: unknown) => localStorage.setItem(`cardiosignal.${name}`, JSON.stringify(value));
const metric = (id: string, name: string): MetricInfo => ({ id, name, unit: "signal", better: "lower", requires: "reference", formula: "x", meaning: "", caution: "", meaningful_zero: true });
const method = (label: string, value: number): MethodConfig => ({ label, steps: [{ algorithm: "butterworth", parameters: { order: value } }] });

describe("lists of editors", () => {
  const input = { "GET /catalogue": rich, "GET /recordings": [recording("a")], "POST /analysis/preview": { condition: condition(), methods: [] }, "POST /analysis/response": [] };

  it("keeps the open method open when one above it is removed", async () => {
    store("methods", [method("First", 1), method("Second", 2), method("Third", 3)]);
    fakeBackend(input);
    renderApp("/filtering");
    await userEvent.click(await screen.findByRole("button", { name: "Second" }));
    await userEvent.click(screen.getByRole("button", { name: "Remove First" }));
    expect(screen.getByLabelText("Label")).toHaveValue("Second");
    expect(screen.getByLabelText("Order")).toHaveValue("2");
  });

  it("does not hand invalid text to the noise component that moves up", async () => {
    store("noiseEnabled", true);
    store("noise", DEFAULT_NOISE);
    fakeBackend(input);
    renderApp("/noise");
    const first = await screen.findByLabelText("Lowest frequency of baseline_wander");
    fireEvent.change(first, { target: { value: "abc" } });
    expect(first).toBeInvalid();
    await userEvent.click(screen.getByRole("button", { name: "Remove component 1" }));
    expect(screen.queryByDisplayValue("abc")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Lowest frequency of powerline")).toHaveValue("20");
  });

  it("asks for the noise recording instead of choosing one", async () => {
    store("noiseEnabled", true);
    store("noise", { ...DEFAULT_NOISE, components: [DEFAULT_NOISE.components[0]!] } satisfies NoiseConfig);
    fakeBackend(input);
    renderApp("/noise");
    await userEvent.selectOptions(await screen.findByLabelText("Component 1"), "recorded");
    expect(screen.getByLabelText("Noise recording")).toHaveDisplayValue("Choose a recording");
  });

  it("requests no response while two methods share a label", async () => {
    store("methods", [method("Same", 1), method("Same ", 2)]);
    const calls = fakeBackend({ ...input, "POST /analysis/response": new Problem(422, "Labels must differ.") });
    renderApp("/filtering");
    expect(await screen.findByText("Every method needs its own label.")).toBeInTheDocument();
    await act(() => new Promise((resolve) => setTimeout(resolve, 400)));
    expect(calls.filter((call) => call.path.startsWith("/analysis"))).toEqual([]);
    expect(screen.queryByText("Labels must differ.")).not.toBeInTheDocument();
  });
});

describe("Overview", () => {
  const rmse = metric("rmse", "RMSE");
  const base = { "GET /catalogue": { ...rich, metrics: [metric("snr_db", "SNR"), rmse, metric("mae", "MAE")] } };

  it("does not count algorithms that are superseded", async () => {
    fakeBackend(base);
    renderApp("/");
    expect(await screen.findByRole("heading", { name: `${catalogue.algorithms.length} algorithms` })).toBeInTheDocument();
    expect(screen.queryByText(/Combined filters/)).not.toBeInTheDocument();
  });

  it("marks them in the reference", async () => {
    fakeBackend(base);
    renderApp("/documentation/reference");
    expect(await screen.findAllByText("Superseded")).toHaveLength(1);
  });

  it("offers only metrics that the latest experiment computed", async () => {
    const evaluation = { dc_mode: "remove_mean" as const, edge_exclusion_s: 1, metrics: ["mae", "rmse"], qrs_tolerance_ms: 150 };
    fakeBackend({ ...base, "GET /experiments": [experiment("e", { evaluation, primary_metric: "rmse" })] });
    renderApp("/");
    const select = await screen.findByLabelText("Metric");
    expect(select).toHaveValue("rmse");
    expect(within(select).getAllByRole("option").map((item) => item.textContent)).toEqual(["RMSE", "MAE"]);
  });
});

describe("import dialog", () => {
  const open = async () => {
    await userEvent.click(await screen.findByRole("button", { name: "Add recording" }));
    return screen.getByRole("dialog", { hidden: true });
  };

  it("counts added and known recordings separately", async () => {
    const items: Recording[] = [recording("a", { already_existed: true }), recording("b"), recording("c")];
    fakeBackend({ "GET /recordings": items, "POST /recordings/wfdb": items });
    renderApp("/");
    await screen.findByText("Recording a", { exact: false });
    const dialog = await open();
    await userEvent.click(within(dialog).getByRole("button", { name: /^WFDB files/, hidden: true }));
    const files = [new File(["x"], "r.hea"), new File(["x"], "r.dat")];
    await userEvent.upload(dialog.querySelector<HTMLInputElement>("input[type=file]")!, files);
    await userEvent.click(within(dialog).getAllByRole("button", { name: /^Import/, hidden: true }).at(-1)!);
    expect(await screen.findByText(/^2 recordings were added\. 1 was imported before/)).toBeInTheDocument();
  });

  it("forgets the chosen file when the source changes", async () => {
    fakeBackend();
    renderApp("/noise");
    const dialog = await open();
    const tab = (name: string) => userEvent.click(within(dialog).getByRole("button", { name, hidden: true }));
    await tab("CSV file");
    await userEvent.upload(dialog.querySelector<HTMLInputElement>("input[type=file]")!, new File(["1"], "a.csv"));
    const submit = () => within(dialog).getAllByRole("button", { name: /^Import/, hidden: true }).at(-1)!;
    expect(submit()).toBeEnabled();
    await tab("WFDB files");
    await tab("CSV file");
    expect(submit()).toBeDisabled();
  });
});

describe("Experiment Center", () => {
  const config: ExperimentConfig = { ...experiment("x").config, name: "Mine", seeds: [4, 5] };
  const saved = { id: "des_1", name: "Mine", created_at: "2026-01-01T12:00:00+00:00", updated_at: "2026-01-01T12:00:00+00:00", config };
  const base = { "GET /catalogue": rich, "GET /recordings": [recording("a"), recording("b")], "GET /designs": [saved] };

  it("ends the message about a submission with the next change", async () => {
    fakeBackend({ ...base, "POST /experiments": experiment("exp_1", config) });
    renderApp("/experiments");
    await userEvent.click(await screen.findByRole("button", { name: "Load" }));
    await userEvent.click(screen.getByRole("button", { name: "Run experiment" }));
    expect(await screen.findByText(/was submitted as/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Name"), " 2");
    expect(screen.queryByText(/was submitted as/)).not.toBeInTheDocument();
  });

  it("drops invalid text when a design is loaded", async () => {
    fakeBackend(base);
    renderApp("/experiments");
    await userEvent.click(await screen.findByRole("button", { name: "Load" }));
    const end = () => screen.getAllByLabelText(/^(End|To)/)[0]!;
    fireEvent.change(end(), { target: { value: "abc" } });
    expect(end()).toBeInvalid();
    await userEvent.click(screen.getByRole("button", { name: "Load" }));
    expect(end()).toHaveValue("30");
  });

  it("names the paired recording and asks to remove a lost one", async () => {
    const paired = (id: string) => ({ ...saved, config: { ...config, recordings: [{ ...config.recordings[0]!, paired_reference_id: id }] } });
    fakeBackend({ ...base, "GET /designs": [paired("gone")] });
    renderApp("/experiments");
    await userEvent.click(await screen.findByRole("button", { name: "Load" }));
    expect(screen.getByText(/Compared with the paired clean recording that is no longer available/)).toBeInTheDocument();
    expect(screen.getByText("Remove recordings that are no longer available.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Run experiment" })).toBeDisabled();
  });
});

describe("Results", () => {
  const run = (index: number, id: string) => ({
    index, recording_id: id, selection: { recording_id: id, channel: 0, start_s: 0, end_s: 30 }, noise_label: "emg 0", seed: 1, method: "No processing", status: "completed", error: null,
  });

  it("tells recordings with the same name apart", async () => {
    const calls: string[] = [];
    fakeBackend({
      "GET /catalogue": { ...rich, metrics: [metric("rmse", "RMSE")] },
      "GET /recordings": [recording("a", { name: "Twin" }), recording("b", { name: "Twin" })],
      "GET /experiments": [experiment("exp_1", { methods: [METHOD_PRESETS[0]!] })],
      "GET /experiments/exp_1/overview": {
        metrics: [metric("rmse", "RMSE")], conditions: [], categories: catalogue.evidence_categories, default_baseline: "No processing", primary_metric: "rmse", signals_stored: true,
        recordings: ["a", "b"].map((id) => ({ id, name: "Twin", dataset: null, source: id, contained_noise: null })),
      },
      "GET /experiments/exp_1/runs": [run(0, "a"), run(1, "b")],
      "GET /experiments/exp_1/summary": { metric: metric("rmse", "RMSE"), baseline: "No processing", confidence: 0.95, correction: "condition", conditions: [], notes: [] },
      "GET /experiments/exp_1/runs/0": (call: Call) => (calls.push(call.path), new Problem(404, "none")),
      "GET /experiments/exp_1/runs/1": (call: Call) => (calls.push(call.path), new Problem(404, "none")),
    });
    renderApp("/results/exp_1");
    await userEvent.click(await screen.findByRole("button", { name: "Signals" }));
    const select = await screen.findByLabelText("Signal");
    const names = within(select).getAllByRole("option").map((item) => item.textContent ?? "");
    expect(names).toHaveLength(2);
    expect(names[1]).toBe(`${names[0]} (2)`);
  });
});

describe("navigation", () => {
  beforeEach(() => vi.spyOn(window, "scrollTo"));

  it("starts every page at its top", async () => {
    fakeBackend();
    renderApp("/");
    await screen.findByRole("heading", { level: 1 });
    vi.mocked(window.scrollTo).mockClear();
    await userEvent.click(screen.getByRole("link", { name: "Noise Laboratory" }));
    await waitFor(() => expect(window.scrollTo).toHaveBeenCalledWith({ top: 0 }));
  });
});

it("repeats a failed request once the backend is back", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    let running = false;
    const view = { condition: condition(), methods: [] };
    const answers = { "GET /recordings": [recording("a")], "POST /analysis/preview": view };
    fakeBackend(answers);
    const answer = globalThis.fetch;
    vi.stubGlobal("fetch", (input: string, options?: RequestInit) =>
      running || !input.includes("/analysis/") ? answer(input, options) : Promise.reject(new TypeError("refused")));
    renderApp("/noise");
    expect(await screen.findByText("The backend cannot be reached. Start it and try again.")).toBeInTheDocument();
    running = true;
    await act(() => vi.advanceTimersByTimeAsync(11_000));
    await waitFor(() => expect(screen.queryByText("The backend cannot be reached. Start it and try again.")).not.toBeInTheDocument());
  } finally {
    vi.useRealTimers();
  }
});
