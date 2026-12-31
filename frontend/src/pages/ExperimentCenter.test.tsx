import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { experiment, fakeBackend, Problem, recording, type Call } from "../test/backend";
import { renderApp } from "../test/render";
import type { ExperimentConfig } from "../types/api";
import { DEFAULT_NOISE } from "../utils/defaults";
import { countRuns, formatSeeds, parseLevels, parseSeeds } from "./ExperimentCenter";

describe("design notation", () => {
  it.each([
    ["1-5", [1, 2, 3, 4, 5]],
    ["3, 1; 9 9", [3, 1, 9]],
    ["0", [0]],
    ["", null],
    ["5-1", null],
    ["1.5", null],
    ["-3", null],
    ["1-1000", null],
    ["4294967296", null],
  ])("reads seeds %j", (text, expected) => expect(parseSeeds(text)).toEqual(expected));

  it.each([[[1, 2, 3, 7]], [[5]], [[3, 1, 2]], [[0, 1, 4, 5]]])("writes %j so that it reads back the same", (seeds) => {
    expect(parseSeeds(formatSeeds(seeds))).toEqual(seeds);
  });

  it.each([
    ["24, 6 0;-6", [24, 6, 0, -6]],
    ["6, 6", [6]],
    ["abc", null],
    ["200", null],
    ["", null],
  ])("reads SNR levels %j", (text, expected) => expect(parseLevels(text)).toEqual(expected));

  it("does not repeat noise-free runs for every seed", () => {
    const recordings = [{ recording_id: "a", channel: 0, start_s: 0, end_s: 30 }];
    expect(countRuns({ recordings, conditions: [], includeClean: false }, 5, 2)).toBe(2);
    expect(countRuns({ recordings, conditions: [DEFAULT_NOISE], includeClean: true }, 5, 2)).toBe(12);
  });
});

it("submits exactly the design that is shown", async () => {
  const stored = experiment("exp_1", { name: "Sweep" });
  const calls = fakeBackend({
    "GET /recordings": [recording("a"), recording("b")],
    "GET /experiments": () => (calls.some((call: Call) => call.method === "POST") ? [stored] : []),
    "POST /experiments": stored,
  });
  const user = userEvent.setup();
  renderApp("/experiments");
  const start = await screen.findByRole("button", { name: "Run experiment" });
  expect(start).toBeDisabled();
  expect(screen.getByText("Give the experiment a name.")).toBeInTheDocument();

  await user.type(screen.getByLabelText("Name"), "Sweep");
  await user.click(screen.getByRole("button", { name: "Add active segment" }));
  await user.selectOptions(screen.getByLabelText("Add another recording"), "b");
  await user.clear(screen.getByLabelText(/^SNR levels/));
  await user.type(screen.getByLabelText(/^SNR levels/), "12, 0");
  await user.click(screen.getByRole("button", { name: "Add one per level" }));
  await user.clear(screen.getByLabelText("Random seeds"));
  await user.type(screen.getByLabelText("Random seeds"), "1-3");
  await user.click(start);

  expect(await screen.findByText(/was submitted as/)).toHaveTextContent("exp_1");
  const config = calls.find((call) => call.method === "POST")!.body as ExperimentConfig;
  expect(config.recordings.map((item) => [item.recording_id, item.start_s, item.end_s])).toEqual([["a", 0, 30], ["b", 0, 30]]);
  expect(config.noise_conditions.map((item) => [item.label, item.target_snr_db])).toEqual([["Mixed noise, 12 dB", 12], ["Mixed noise, 0 dB", 0]]);
  expect(config.seeds).toEqual([1, 2, 3]);
  expect(await screen.findByText("1 stored")).toBeInTheDocument();
});

it("shows why the backend refused a design", async () => {
  fakeBackend({ "GET /recordings": [recording("a")], "POST /experiments": new Problem(422, "The segment is too short.") });
  const user = userEvent.setup();
  renderApp("/experiments");
  await user.type(await screen.findByLabelText("Name"), "Short");
  await user.click(screen.getByRole("button", { name: "Add active segment" }));
  await user.click(screen.getByRole("button", { name: "Run experiment" }));
  expect(await screen.findByText("The segment is too short.")).toBeInTheDocument();
  expect(screen.queryByText(/was submitted as/)).not.toBeInTheDocument();
});

it("reports whether a repetition gave identical results", async () => {
  fakeBackend({
    "GET /recordings": [recording("a")],
    "GET /experiments": [experiment("exp_2", {}, { parent_id: "exp_1" }), experiment("exp_1")],
    "GET /experiments/exp_2/verification": {
      original_id: "exp_1", compared_runs: 4, expected_runs: 4, identical_runs: 3, mismatched_runs: [2],
      largest_relative_metric_difference: 1e-9, environment_changes: { numpy: ["2.5.0", "2.6.0"] }, complete: true,
    },
  });
  renderApp("/experiments");
  const text = await screen.findByText(/3 of 4 runs are bit-identical/);
  expect(text).toHaveTextContent("1.00e-9");
  await waitFor(() => expect(screen.getByText(/numpy 2\.5\.0 to 2\.6\.0/)).toBeInTheDocument());
  expect(within(text).getByRole("link")).toHaveAttribute("href", "/results/exp_1");
});
