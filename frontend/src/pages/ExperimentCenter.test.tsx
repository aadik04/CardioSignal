import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { catalogue, experiment, fakeBackend, Problem, recording, type Call } from "../test/backend";
import { renderApp } from "../test/render";
import type { ExperimentConfig, MetricInfo, SavedDesign } from "../types/api";
import { DEFAULT_NOISE } from "../utils/defaults";
import { countRuns, formatSeeds, parseLevels, parseSeeds } from "./ExperimentCenter";

const submitted = (call: Call) => call.method === "POST" && call.path === "/experiments";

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
    ["0x10", null],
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
    "GET /experiments": () => (calls.some(submitted) ? [stored] : []),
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
  const config = calls.find(submitted)!.body as ExperimentConfig;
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

it.each([
  [0, 0, /Nothing can be compared/, /bit-identical/],
  [3, 3, /3 of 3 runs are bit-identical/, /difference/],
])("does not count missing runs as different (%i compared)", async (compared_runs, identical_runs, expected, absent) => {
  fakeBackend({
    "GET /recordings": [recording("a")],
    "GET /experiments": [experiment("exp_2", {}, { parent_id: "exp_1" }), experiment("exp_1", {}, { status: "cancelled" })],
    "GET /experiments/exp_2/verification": {
      original_id: "exp_1", compared_runs, expected_runs: 96, identical_runs, mismatched_runs: [],
      largest_relative_metric_difference: 0, environment_changes: {}, complete: false,
    },
  });
  renderApp("/experiments");
  const text = await screen.findByText(expected);
  expect(text).not.toHaveTextContent(absent);
  if (compared_runs > 0) expect(text).toHaveTextContent("93 of 96 runs exist in one of the two only.");
});

describe("saved designs", () => {
  const design = (id: string, name: string): SavedDesign => ({ id, name, created_at: "2026-01-01T12:00:00+00:00", updated_at: "2026-01-01T12:00:00+00:00", config: { ...experiment("x", { name, seeds: [4, 5], primary_metric: "rmse", store_signals: false }).config } });
  const rmse: MetricInfo = { id: "rmse", name: "RMSE", unit: "signal", better: "lower", requires: "reference", formula: "x", meaning: "", caution: "", meaningful_zero: true };

  /** Behaves like the backend: what is saved is listed afterwards. */
  function library(...names: string[]) {
    let items = names.map((name, index) => design(`des_${index + 1}`, name));
    const calls = fakeBackend({
      "GET /catalogue": { ...catalogue, metrics: [rmse, { ...rmse, id: "mae", name: "MAE" }] },
      "GET /recordings": [recording("a")],
      "GET /designs": () => items,
      "POST /designs": ({ body }: Call) => {
        const config = body as ExperimentConfig;
        items = [{ ...design("des_new", config.name), config }, ...items];
        return items[0];
      },
      "PUT /designs/des_1": ({ body }: Call) => (items = [{ ...items[0]!, config: body as ExperimentConfig }])[0],
      "DELETE /designs/des_1": () => ((items = items.filter((item) => item.id !== "des_1")), null),
      "POST /designs/read": ({ body }: Call) => (body as { document: ExperimentConfig }).document,
    });
    return calls;
  }

  it("loads, changes and saves a design", async () => {
    const calls = library("Pilot");
    const user = userEvent.setup();
    renderApp("/experiments");
    await user.click(await screen.findByRole("button", { name: "Load" }));
    expect(screen.getByLabelText("Name")).toHaveValue("Pilot");
    expect(screen.getByLabelText("Random seeds")).toHaveValue("4-5");
    expect(screen.getByLabelText("Primary metric")).toHaveValue("rmse");
    expect(screen.getByLabelText(/^Store the signals/)).not.toBeChecked();
    await user.clear(screen.getByLabelText("Random seeds"));
    await user.type(screen.getByLabelText("Random seeds"), "7");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("The design Pilot was saved.")).toBeInTheDocument();
    const body = calls.find((call) => call.method === "PUT")!.body as ExperimentConfig;
    expect(body).toMatchObject({ seeds: [7], primary_metric: "rmse", store_signals: false });
  });

  it("duplicates under a free name and deletes only after confirmation", async () => {
    const calls = library("Pilot", "Pilot (2)");
    const user = userEvent.setup();
    renderApp("/experiments");
    await user.click((await screen.findAllByRole("button", { name: "Duplicate" }))[0]!);
    expect(await screen.findByText("Pilot (3)")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete Pilot" }));
    expect(calls.some((call) => call.method === "DELETE")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Delete design" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Delete Pilot" })).not.toBeInTheDocument());
    expect(screen.getByRole("button", { name: "Delete Pilot (2)" })).toBeInTheDocument();
  });

  it("opens a design file and explains one that is not JSON", async () => {
    library();
    const user = userEvent.setup();
    renderApp("/experiments");
    const input = await screen.findByLabelText("Design file");
    await user.upload(input, new File(["not json"], "broken.json", { type: "application/json" }));
    expect(await screen.findByText("broken.json is not a JSON file.")).toBeInTheDocument();
    await user.upload(input, new File([JSON.stringify(design("d", "From file").config)], "pilot.json", { type: "application/json" }));
    expect(await screen.findByText(/The design from pilot.json is in the form/)).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("From file");
    expect(screen.getByRole("button", { name: "Save design" })).toBeInTheDocument();
  });

  it("keeps the primary metric among the computed ones", async () => {
    const calls = library("Pilot");
    const user = userEvent.setup();
    renderApp("/experiments");
    await user.click(await screen.findByRole("button", { name: "Load" }));
    await user.click(screen.getByLabelText(/^Compute every metric/));
    await user.click(screen.getByLabelText("RMSE"));
    expect(screen.getByLabelText("Primary metric")).toHaveValue("");
    await user.click(screen.getByRole("button", { name: "Save as new design" }));
    await screen.findByText(/was saved/);
    const body = calls.find((call) => call.method === "POST" && call.path === "/designs")!.body as ExperimentConfig;
    expect(body.evaluation.metrics).toEqual(["mae"]);
    expect(body.primary_metric).toBeNull();
  });
});

it("shows what the examination of a design finds", async () => {
  fakeBackend({
    "GET /recordings": [recording("a")],
    "POST /experiments/review": { runs: 6, stored_bytes: 2_500_000, sources: 1, remarks: [{ kind: "problem", text: "Method X needs a reference input." }, { kind: "caution", text: "All signals come from one recording." }] },
  });
  const user = userEvent.setup();
  renderApp("/experiments");
  await user.click(await screen.findByRole("button", { name: "Add active segment" }));
  // The name is still missing. That does not keep the design from being examined.
  expect(await screen.findByText("Method X needs a reference input.")).toBeInTheDocument();
  expect(screen.getByText("These parts cannot give a result")).toBeInTheDocument();
  expect(screen.getByText("2.50 MB")).toBeInTheDocument();
});

it("states which recordings belong together", async () => {
  const calls = fakeBackend({ "GET /recordings": [recording("a")], "POST /experiments": experiment("exp_1") });
  const user = userEvent.setup();
  renderApp("/experiments");
  await user.click(await screen.findByRole("button", { name: "Add active segment" }));
  await user.type(screen.getByLabelText("Name"), "x");
  await user.type(screen.getByLabelText("Independent source (optional)"), "p7");
  await user.click(screen.getByRole("button", { name: "Run experiment" }));
  await screen.findByText(/was submitted as/);
  expect((calls.find(submitted)!.body as ExperimentConfig).recordings[0]!.source).toBe("p7");
});
