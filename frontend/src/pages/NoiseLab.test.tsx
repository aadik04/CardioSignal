import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { condition, fakeBackend, recording, trace } from "../test/backend";
import { renderApp } from "../test/render";
import type { NoiseDetails, PreviewView } from "../types/api";
import { newSeed } from "./NoiseLab";

const component = (name: string): NoiseDetails => ({
  type: "emg", name, version: "1.0", parameters: {}, onset_s: 0, end_s: 30, rms_amplitude: 0.1, peak_amplitude: 0.3, waveform: trace(),
});
const NOISE = {
  waveform: trace(),
  psd: { f: [0, 1], p: [1, 1], settings: {} },
  components: [component("Muscle"), component("Drift")],
  achieved: { power_snr_db: 5 },
  check: { definition: "power" as const, scope: "segment" as const, target_db: 5, measured_db: 5.00000000001, deviation_db: 1e-11 },
  stored: false,
};
const preview = (part = {}): PreviewView => ({ condition: condition({ noise: { ...NOISE, ...part }, noise_label: "Mixed noise" }), methods: [] });
const seeds = (calls: { path: string; body: unknown }[]) => calls.filter((call) => call.path === "/analysis/preview").map((call) => (call.body as { seed: number }).seed);

describe("Noise Laboratory", () => {
  it("shows the target next to the SNR that was measured", async () => {
    fakeBackend({ "GET /recordings": [recording("a")], "POST /analysis/preview": preview() });
    renderApp("/noise");
    expect(await screen.findByText("5.0000 dB")).toBeInTheDocument();
    expect(screen.getByText("below 0.000001 dB")).toBeInTheDocument();
    expect(screen.getByText("Noisy signal minus clean signal")).toBeInTheDocument();
  });

  it("does not hide a deviation from the target", async () => {
    fakeBackend({ "GET /recordings": [recording("a")], "POST /analysis/preview": preview({ check: { ...NOISE.check, measured_db: 5.0004, deviation_db: 4e-4 } }) });
    renderApp("/noise");
    expect(await screen.findByText("5.0004 dB")).toBeInTheDocument();
    expect(screen.queryByText("below 0.000001 dB")).not.toBeInTheDocument();
  });

  it("says that an SNR is undefined instead of showing a number", async () => {
    fakeBackend({ "GET /recordings": [recording("a")], "POST /analysis/preview": preview({ check: null, achieved: { power_snr_db: null } }) });
    renderApp("/noise");
    expect(await screen.findByText(/^Undefined/)).toBeInTheDocument();
  });

  it("plots every component and their sum", async () => {
    fakeBackend({ "GET /recordings": [recording("a")], "POST /analysis/preview": preview() });
    renderApp("/noise");
    const names = "Waveforms: Clean reference, Noise 1: Muscle, Noise 2: Drift, Total noise, Clean plus noise";
    expect(await screen.findByLabelText(names)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Show each component"));
    expect(screen.getByLabelText("Waveforms: Clean reference, Noise, Clean plus noise")).toBeInTheDocument();
  });

  it("generates the noise again with a new seed", async () => {
    const calls = fakeBackend({ "GET /recordings": [recording("a")], "POST /analysis/preview": preview() });
    renderApp("/noise");
    await screen.findByText("5.0000 dB");
    vi.spyOn(Math, "random").mockReturnValue(0.5);
    await userEvent.click(screen.getByRole("button", { name: "Regenerate with a new seed" }));
    await waitFor(() => expect(seeds(calls)).toEqual([1, 500000]));
    expect(screen.getByLabelText("Random seed")).toHaveValue("500000");
  });

  it("saves exactly the condition on screen", async () => {
    const saved = recording("n", { name: "Noisy", has_ground_truth: true });
    const calls = fakeBackend({ "GET /recordings": () => (calls.some((call) => call.path === "/recordings/noisy") ? [recording("a"), saved] : [recording("a")]), "POST /analysis/preview": preview(), "POST /recordings/noisy": saved });
    renderApp("/noise");
    await screen.findByText("5.0000 dB");
    await userEvent.click(screen.getByRole("button", { name: "Save to project" }));
    expect(await screen.findByText("Saved as Noisy.")).toBeInTheDocument();
    const sent = calls.find((call) => call.path === "/recordings/noisy")!.body as Record<string, unknown>;
    const shown = calls.find((call) => call.path === "/analysis/preview")!.body as Record<string, unknown>;
    expect([sent.selection, sent.noise, sent.seed]).toEqual([shown.selection, shown.noise, shown.seed]);
  });

  it("does not add noise to a recording that contains added noise", async () => {
    const calls = fakeBackend({ "GET /recordings": [recording("n", { has_ground_truth: true })], "POST /analysis/preview": preview({ stored: true, check: null }) });
    renderApp("/noise");
    expect(await screen.findByText(/Noise was already added to this recording/)).toBeInTheDocument();
    await screen.findByText("Stored noise");
    expect(screen.queryByRole("button", { name: "Save to project" })).not.toBeInTheDocument();
    expect((calls.find((call) => call.path === "/analysis/preview")!.body as { noise: unknown }).noise).toBeNull();
  });
});

it("never draws the same seed twice in a row", () => {
  vi.spyOn(Math, "random").mockReturnValue(0);
  expect(newSeed(1)).toBe(2);
  expect(newSeed(7)).toBe(1);
});
