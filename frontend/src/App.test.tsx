import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { experiment, fakeBackend, project, recording } from "./test/backend";
import { renderApp } from "./test/render";

const PAGES: [string, string][] = [
  ["/signals", "Signal Explorer"],
  ["/noise", "Noise Laboratory"],
  ["/filtering", "Filtering Laboratory"],
  ["/adaptive", "Adaptive Processing"],
  ["/quality", "Signal Quality"],
  ["/experiments", "Experiment Center"],
  ["/results", "Results and Comparisons"],
  ["/settings", "Settings"],
];

it.each(PAGES)("opens %s without data and without invented content", async (address, title) => {
  fakeBackend();
  renderApp(address);
  expect(await screen.findByRole("heading", { level: 1, name: title })).toBeInTheDocument();
  expect(screen.queryByText(/could not be displayed|went wrong/i)).not.toBeInTheDocument();
  expect(screen.getByText("No recording")).toBeInTheDocument();
});

it("shows an honest empty state on the overview", async () => {
  fakeBackend();
  renderApp();
  expect(await screen.findByText(project.research_question)).toBeInTheDocument();
  expect(screen.getByText("Working hypothesis, not an established result")).toBeInTheDocument();
  expect(screen.getByText("No results yet")).toBeInTheDocument();
});

it("saves an edited research question", async () => {
  const calls = fakeBackend({
    "PUT /project": (call: { body: unknown }) => ({ ...project, ...(call.body as object), revision: 2 }),
  });
  const user = userEvent.setup();
  renderApp();
  await user.click(await screen.findByRole("button", { name: "Edit" }));
  const field = screen.getByLabelText("Research question");
  await user.clear(field);
  await user.type(field, "A better question?");
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("A better question?")).toBeInTheDocument();
  expect(calls.find((call) => call.method === "PUT")!.body).toMatchObject({ research_question: "A better question?", hypothesis: project.hypothesis });
});

it("says how to start the backend when it does not answer", async () => {
  vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
  renderApp();
  expect(await screen.findByText(/The backend is not running/)).toBeInTheDocument();
  expect(screen.getByText("Backend offline")).toBeInTheDocument();
});

it("marks synthetic recordings and replaces a selection that no longer exists", async () => {
  localStorage.setItem("cardiosignal.selection", JSON.stringify({ recording_id: "deleted", channel: 3, start_s: 5, end_s: 9 }));
  fakeBackend({ "GET /recordings": [recording("a"), recording("b", { origin: "measured" })] });
  renderApp("/settings");
  // The segment is only shown once a valid selection is in place.
  expect(await screen.findByText("ECG, 0 s to 30 s")).toBeInTheDocument();
  expect(screen.getByLabelText("Recording")).toHaveValue("a");
  expect(screen.getByRole("option", { name: "Recording a (synthetic)" })).toBeInTheDocument();
  expect(screen.getByRole("option", { name: "Recording b" })).toBeInTheDocument();
});

it("ignores damaged browser storage", async () => {
  localStorage.setItem("cardiosignal.noise", "{broken");
  localStorage.setItem("cardiosignal.methods", JSON.stringify([{ label: "x" }]));
  localStorage.setItem("cardiosignal.draft", JSON.stringify({ name: 3 }));
  fakeBackend({ "GET /recordings": [recording("a")] });
  renderApp("/experiments");
  expect(await screen.findByRole("heading", { level: 1, name: "Experiment Center" })).toBeInTheDocument();
  expect(screen.getByLabelText("Random seeds")).toHaveValue("1-5");
});

it("warns that results on synthetic signals do not describe recorded ECGs", async () => {
  fakeBackend({
    "GET /recordings": [recording("a")],
    "GET /experiments": [experiment("exp_1")],
    "GET /experiments/exp_1/runs": [],
    "GET /experiments/exp_1/overview": {
      metrics: [], conditions: [], recordings: [], default_baseline: "", primary_metric: null, signals_stored: false,
      categories: { synthetic: { number: 1, name: "Synthetic signal with a known clean reference", explanation: "Results describe a mathematical model, not recorded ECGs." } },
    },
  });
  renderApp("/results/exp_1");
  expect(await screen.findByText("Synthetic signal with a known clean reference.")).toBeInTheDocument();
  expect(screen.getByText(/not recorded ECGs/)).toBeInTheDocument();
});

it("adds no noise to a recording that is paired with its clean original", async () => {
  localStorage.setItem("cardiosignal.selection", JSON.stringify({ recording_id: "noisy", channel: 0, start_s: 0, end_s: 30, paired_reference_id: "clean" }));
  const calls = fakeBackend({ "GET /recordings": [recording("noisy", { origin: "measured" }), recording("clean", { origin: "measured" })] });
  renderApp("/filtering");
  const noise = await screen.findByRole("checkbox", { name: /Add controlled noise/ });
  expect(noise).toBeDisabled();
  expect(noise).not.toBeChecked();
  expect(screen.getByText(/already contains the noise/)).toBeInTheDocument();
  await waitFor(() => expect(calls.some((call) => call.path === "/analysis/preview")).toBe(true));
  const request = calls.find((call) => call.path === "/analysis/preview")!.body as { noise: unknown };
  expect(request.noise).toBeNull();
});

it("handles an unknown address", async () => {
  fakeBackend();
  renderApp("/nowhere");
  expect(await screen.findByText("Page not found")).toBeInTheDocument();
});
