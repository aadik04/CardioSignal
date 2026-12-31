import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { catalogue, condition, fakeBackend, Problem, recording, spec, trace, type Call } from "../test/backend";
import { renderApp } from "../test/render";
import type { AvailableResponse, CompletedMethod, MethodConfig, PreviewView, ProcessingRecord, ResponseView } from "../types/api";

const NOISE = {
  waveform: trace(),
  psd: { f: [0, 1], p: [1, 1], settings: {} },
  components: [],
  achieved: { power_snr_db: 5 },
  check: null,
  stored: false,
};

function completed(label: string, part: Partial<CompletedMethod> = {}): CompletedMethod {
  return {
    label,
    status: "completed",
    output: trace(),
    output_psd: { f: [0, 1], p: [1, 1], settings: {} },
    removed: trace(),
    residual: trace(),
    traces: {},
    processing_class: "offline_zero_phase",
    uses_privileged_reference: false,
    settling_s: 0.5,
    elapsed_s: 0.001,
    steps: [],
    warnings: ["Boundary effects may be included."],
    input_metrics: { snr_db: 5 },
    output_metrics: { snr_db: 9 },
    unavailable: {},
    beat_counts: null,
    band_powers: [],
    evaluation_window_s: [1, 29],
    error_breakdown: {
      available: true,
      reason: null,
      distortion_rms: 0.0123,
      sources: [
        { type: "powerline", name: "Power-line interference", input_rms: 0.05, output_rms: 5e-15, reduction_db: 260 },
        { type: "emg", name: "Muscle noise", input_rms: 0.04, output_rms: 0.02, reduction_db: 6.02 },
      ],
    },
    average_beat: { t: [-0.1, 0, 0.1], reference: [0, 1, 0], output: [0, 0.9, 0], beats: 27 },
    ...part,
  };
}

const response = (label: string, part: Partial<AvailableResponse> = {}): AvailableResponse => ({
  label,
  available: true,
  f: [1, 60, 100],
  magnitude_db: [0, -200, -1],
  phase_deg: [0, null, 0],
  group_delay_ms: [2, null, 1],
  designs: [
    {
      name: "Notch filter",
      order: 2,
      order_explanation: "2 poles for each notch",
      passes: 2,
      marks: [{ frequency_hz: 60, kind: "notch", meaning: "notch, 2 Hz wide at -3 dB in one pass", level_db: null }],
      promises: [],
    },
  ],
  half_power_hz: [58.5, 61.5],
  peak_gain_db: 0,
  qrs_delay_ms: 7,
  qrs_delay_variation_ms: 3.4,
  ...part,
});

const labels = (call: Call) => (call.body as { methods: MethodConfig[] }).methods.map((method) => method.label);
const preview = (part: Partial<CompletedMethod> = {}) => (call: Call): PreviewView => ({
  condition: condition({ noise: NOISE, noise_label: "Mixed noise" }),
  methods: labels(call).map((label) => completed(label, part)),
});
const responses = (call: Call): ResponseView[] => labels(call).map((label) => response(label));
const sent = (calls: Call[], path: string) => calls.filter((call) => call.path === path).map((call) => call.body as Record<string, unknown>);

const lab = (answers: Record<string, unknown> = {}) =>
  fakeBackend({ "GET /recordings": [recording("a")], "POST /analysis/preview": preview(), "POST /analysis/response": responses, ...answers });
const METHODS: MethodConfig[] = [{ label: "Low order", steps: [{ algorithm: "butterworth", parameters: { order: 2 } }] }];

describe("Filtering Laboratory", () => {
  beforeEach(() => localStorage.setItem("cardiosignal.methods", JSON.stringify(METHODS)));

  it("shows original, filtered, removed and error signals, and the average beat", async () => {
    lab();
    renderApp("/filtering");
    expect(await screen.findByLabelText(/^Waveforms: Reference, Noisy input, /)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Removed" }));
    expect(screen.getByLabelText(/^Waveforms: .*: input minus output$/)).toBeInTheDocument();
    expect(screen.getByText(/If heartbeats are visible here/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Error signals" }));
    expect(screen.getByLabelText(/output minus reference/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Average beat" }));
    expect(screen.getByLabelText(/^Average beats: Reference, median of 27 beats, /)).toBeInTheDocument();
    expect(screen.getByText(/less variation than real beats have/)).toBeInTheDocument();
  });

  it("states mode and warnings of every method", async () => {
    lab({ "POST /analysis/preview": preview({ processing_class: "causal" }) });
    renderApp("/filtering");
    expect(await screen.findByText("Causal")).toBeInTheDocument();
    expect(screen.queryByText("Offline, zero phase")).not.toBeInTheDocument();
    expect(screen.getByText("Boundary effects may be included.")).toBeInTheDocument();
  });

  it("splits the remaining error by noise type", async () => {
    lab();
    renderApp("/filtering");
    const panel = (await screen.findByRole("heading", { name: "Origin of the remaining error" })).closest("section")!;
    expect(within(panel).getByText("0.01230")).toBeInTheDocument();
    expect(within(panel).getByText("removed")).toBeInTheDocument();
    expect(within(panel).getByText("\u22126.0 dB")).toBeInTheDocument();
  });

  it("explains why a nonlinear method has no split and still shows the input", async () => {
    const reason = "Wavelet denoising is not linear.";
    lab({
      "POST /analysis/preview": preview({
        error_breakdown: { available: false, reason, distortion_rms: null, sources: [{ type: "emg", name: "Muscle noise", input_rms: 0.04, output_rms: null, reduction_db: null }] },
      }),
    });
    renderApp("/filtering");
    expect(await screen.findByText(new RegExp(reason))).toBeInTheDocument();
    expect(screen.getByText("0.04000")).toBeInTheDocument();
  });

  it("shows no error split and no average beat without a reference", async () => {
    lab({ "POST /analysis/preview": preview({ error_breakdown: null, average_beat: null, residual: null }) });
    renderApp("/filtering");
    await screen.findByRole("button", { name: "Removed" });
    expect(screen.queryByText("Origin of the remaining error")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Average beat" })).not.toBeInTheDocument();
  });

  it("describes the design and the measured response", async () => {
    lab();
    renderApp("/filtering");
    expect(await screen.findByLabelText(/^Frequency response/)).toBeInTheDocument();
    expect(screen.getByText("2 (2 poles for each notch), applied twice")).toBeInTheDocument();
    expect(screen.getByText("58.50 Hz, 61.50 Hz")).toBeInTheDocument();
    expect(screen.getByText("7.00 ms on average, varies by 3.40 ms")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Logarithmic" }));
    expect(screen.getByRole("button", { name: "Logarithmic" })).toHaveAttribute("aria-pressed", "true");
  });

  it("gives the reason when a method has no response", async () => {
    lab({ "POST /analysis/response": [{ label: "Wavelet", available: false, reason: "It is signal-dependent." }] });
    renderApp("/filtering");
    expect(await screen.findByText(/It is signal-dependent\./)).toBeInTheDocument();
    expect(screen.queryByLabelText(/^Frequency response/)).not.toBeInTheDocument();
  });

  it("resets the parameters of a step to the defaults", async () => {
    const calls = lab();
    renderApp("/filtering");
    const order = await screen.findByLabelText("Order");
    expect(order).toHaveValue("2");
    await userEvent.click(screen.getByRole("button", { name: "Reset parameters" }));
    expect(order).toHaveValue("4");
    expect(screen.getByRole("button", { name: "Reset parameters" })).toBeDisabled();
    await waitFor(() => expect((sent(calls, "/analysis/preview").at(-1)!.methods as MethodConfig[])[0]!.steps[0]!.parameters).toEqual({}));
  });

  it("offers a superseded algorithm only where it is already used", async () => {
    const old = { ...catalogue.algorithms[1]!, id: "iir", name: "Combined filters", superseded_by: ["butterworth"], parameters: [spec({ name: "order", kind: "int", default: 4 })] };
    const answers = { "GET /catalogue": { ...catalogue, algorithms: [...catalogue.algorithms, old] } };
    lab(answers);
    const first = renderApp("/filtering");
    const select = await screen.findByLabelText("Algorithm");
    expect(within(select).queryByText("Combined filters")).not.toBeInTheDocument();
    await first.navigate("/");
    document.body.innerHTML = "";
    localStorage.setItem("cardiosignal.methods", JSON.stringify([{ label: "Old", steps: [{ algorithm: "iir", parameters: {} }] }]));
    renderApp("/filtering");
    expect(within(await screen.findByLabelText("Algorithm")).getByText("Combined filters")).toBeInTheDocument();
  });

  it("saves exactly the method and the input on screen", async () => {
    const saved = recording("p", { name: "Filtered", is_processed: true });
    const calls = lab({
      "GET /recordings": () => (calls.some((call) => call.path === "/recordings/processed") ? [recording("a"), saved] : [recording("a")]),
      "POST /recordings/processed": saved,
    });
    renderApp("/filtering");
    await screen.findByLabelText(/^Waveforms:/);
    await userEvent.click(screen.getByRole("button", { name: "Apply and save" }));
    expect(await screen.findByText("Saved as Filtered.")).toBeInTheDocument();
    const [body] = sent(calls, "/recordings/processed");
    const shown = sent(calls, "/analysis/preview").at(-1)!;
    expect(body!.method).toEqual((shown.methods as MethodConfig[])[0]);
    for (const name of ["selection", "noise", "seed", "evaluation"]) expect(body![name]).toEqual(shown[name]);
    expect(screen.getByRole("link", { name: "Metadata (JSON)" })).toHaveAttribute("href", "/api/recordings/p/export/metadata");
  });

  it("adds no noise to the output of an algorithm", async () => {
    const calls = lab({ "GET /recordings": [recording("p", { is_processed: true })] });
    renderApp("/filtering");
    expect(await screen.findByText(/Not available for the output of an algorithm/)).toBeInTheDocument();
    expect(screen.getByRole("checkbox", { name: /^Add controlled noise/ })).toBeDisabled();
    await waitFor(() => expect(sent(calls, "/analysis/preview").length).toBeGreaterThan(0));
    for (const body of sent(calls, "/analysis/preview")) expect(body.noise ?? null).toBeNull();
  });

  it("reports a failed save", async () => {
    lab({ "POST /recordings/processed": new Problem(422, "The cutoff is above Nyquist.") });
    renderApp("/filtering");
    await screen.findByLabelText(/^Waveforms:/);
    await userEvent.click(screen.getByRole("button", { name: "Apply and save" }));
    expect(await screen.findByText("The cutoff is above Nyquist.")).toBeInTheDocument();
    expect(screen.queryByText(/^Saved as/)).not.toBeInTheDocument();
  });
});

describe("history of a filtered recording", () => {
  const history: ProcessingRecord = {
    method: METHODS[0]!,
    processing_class: "causal",
    steps: [{ algorithm: "butterworth", name: "Butterworth filter", version: "1.0", parameters: { order: 2 }, processing_class: "causal", diagnostics: {}, delay_samples: null, transient_s: 0.1, reference: null, elapsed_s: 0.001 }],
    fs_hz: 360,
    source_recording_id: "a",
    source_name: "Recording a",
    source_digest: "0",
    selection: { recording_id: "a", channel: 0, start_s: 0, end_s: 30 },
    noise: null,
    seed: null,
    input_digest: "1",
    output_digest: "2",
    uses_privileged_reference: false,
    warnings: ["The segment is short."],
    evaluation: { reference_kind: "none", window_s: [1, 29], input_metrics: {}, output_metrics: {}, unavailable: {} },
    engine_version: "0.4.0",
    environment: { scipy: "1.18.1", PyWavelets: "1.10.0" },
  };
  const explorer = (metadata: Record<string, unknown>) => {
    localStorage.setItem("cardiosignal.selection", JSON.stringify({ recording_id: "p", channel: 0, start_s: 0, end_s: 30 }));
    fakeBackend({ "GET /recordings": [recording("p", { name: "Filtered", is_processed: true, source_format: "processing", metadata }), recording("a")] });
    renderApp("/signals");
  };

  it("shows method, mode, origin and software", async () => {
    explorer({ processing: history });
    const panel = (await screen.findByRole("heading", { name: "Processing history" })).closest("section")!;
    expect(within(panel).getByText("Low order")).toBeInTheDocument();
    expect(within(panel).getAllByText("Causal").length).toBeGreaterThan(0);
    expect(within(panel).getByText("CardioSignal 0.4.0, SciPy 1.18.1, PyWavelets 1.10.0")).toBeInTheDocument();
    expect(within(panel).getByText("The segment is short.")).toBeInTheDocument();
    await userEvent.click(within(panel).getByRole("button", { name: "Show" }));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Processing history" })).not.toBeInTheDocument());
  });

  it("still marks a recording whose history is damaged", async () => {
    explorer({ processing: { unreadable_history: "{broken" } });
    expect(await screen.findByText(/its history cannot be read/)).toBeInTheDocument();
  });
});
