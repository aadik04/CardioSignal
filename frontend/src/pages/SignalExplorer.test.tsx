import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { fakeBackend, recording, trace } from "../test/backend";
import { renderApp } from "../test/render";

const view = { ...trace(), fs: 360, unit: "mV", channel_name: "ECG", component: "observed", beats_s: [], statistics: { minimum: -1, maximum: 1, mean: 0, sd: 0.2, missing_samples: 0 } };
const channel = (unit: string) => [{ index: 0, name: "ECG", unit, minimum: -1, maximum: 1, mean: 0, sd: 0.2, missing_samples: 0, gaps: 0 }];

async function compare(first: string, second: string) {
  fakeBackend({
    "GET /recordings": [recording("a", { channels: channel(first) }), recording("b", { channels: channel(second) })],
    "GET /recordings/a/signal": view,
    "GET /recordings/b/signal": view,
  });
  renderApp("/signals");
  await userEvent.selectOptions(await screen.findByLabelText("Add a signal"), "b/0");
}

describe("Signal Explorer", () => {
  it("shows signals in the same unit on one scale", async () => {
    await compare("mV", "mV");
    expect(await screen.findByText(/All signals share one amplitude scale/)).toBeInTheDocument();
    expect(screen.getByLabelText("Overlay")).toBeInTheDocument();
  });

  it.each([["mV", "uV"], ["unknown", "unknown"]])("does not suggest that %s and %s can be compared", async (first, second) => {
    await compare(first, second);
    expect(await screen.findByText(/Do not compare their heights/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Overlay")).not.toBeInTheDocument();
  });

  it("shows the stored clean signal and noise of a noisy recording", async () => {
    fakeBackend({ "GET /recordings": [recording("n", { has_ground_truth: true })], "GET /recordings/n/signal": view });
    renderApp("/signals");
    const all = "Waveforms: Noisy signal: Recording n, ECG (mV), Clean signal: Recording n, ECG (mV), Added noise: Recording n, ECG (mV)";
    expect(await screen.findByLabelText(all)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Clean signal and noise"));
    await waitFor(() => expect(screen.getByLabelText("Waveforms: Recording n, ECG (mV)")).toBeInTheDocument());
  });

  it("shows import warnings and the original start time", async () => {
    fakeBackend({ "GET /recordings": [recording("a", { warnings: ["Channel ECG is constant."], start_time_s: 5 })], "GET /recordings/a/signal": view });
    renderApp("/signals");
    expect(await screen.findByText("Channel ECG is constant.")).toBeInTheDocument();
    expect(screen.getByText(/^5 s in the source/)).toBeInTheDocument();
  });

  it("lets a deleted paired recording be unset", async () => {
    localStorage.setItem("cardiosignal.selection", JSON.stringify({ recording_id: "a", channel: 0, start_s: 0, end_s: 30, paired_reference_id: "gone" }));
    fakeBackend({ "GET /recordings": [recording("a", { origin: "measured" })], "GET /recordings/a/signal": view });
    renderApp("/signals");
    const select = await screen.findByLabelText(/^Paired clean recording/);
    expect(select).toHaveDisplayValue("Recording no longer available");
    await userEvent.selectOptions(select, "None");
    await waitFor(() => expect(screen.queryByLabelText(/^Paired clean recording/)).not.toBeInTheDocument());
  });
});
