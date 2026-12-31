import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { fakeBackend, recording } from "../test/backend";
import { renderApp } from "../test/render";

async function generate(warnings: string[]) {
  const calls = fakeBackend({
    "GET /recordings": () => (calls.some((call) => call.method === "POST") ? [recording("a", { warnings })] : []),
    "POST /recordings/synthetic": recording("a", { warnings }),
  });
  renderApp("/noise");
  await userEvent.click(await screen.findByRole("button", { name: "Add recording" }));
  await userEvent.click(await screen.findByRole("button", { name: "Generate recording", hidden: true }));
}

it("stays open to show what deserves attention", async () => {
  await generate(["The T wave overlaps the next P wave."]);
  expect(await screen.findByText("Recording a was added. Please check:")).toBeInTheDocument();
  expect(screen.getByText("The T wave overlaps the next P wave.")).toBeInTheDocument();
});

it("closes after an import without remarks", async () => {
  await generate([]);
  await screen.findByText("Save noisy recording");
  expect(screen.queryByText(/Please check/)).not.toBeInTheDocument();
});
