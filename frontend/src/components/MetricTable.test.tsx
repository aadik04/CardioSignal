import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { WorkspaceProvider } from "../hooks/useWorkspace";
import { catalogue, fakeBackend } from "../test/backend";
import type { MetricInfo } from "../types/api";
import { MetricTable } from "./MetricTable";

const metric = (id: string, unit: string): MetricInfo => ({ id, name: id, unit, better: "lower", requires: "reference", formula: "x", meaning: `Meaning of ${id}`, caution: `Caution for ${id}`, meaningful_zero: true });

it("shows exact values, reasons for missing ones, and no winner", async () => {
  fakeBackend({ "GET /catalogue": { ...catalogue, metrics: [metric("rmse", "signal"), metric("timing", "ms"), metric("unused", "")] } });
  render(
    <WorkspaceProvider>
      <MetricTable
        unit="uV"
        columns={[
          { label: "Input", values: { rmse: 0.123456789, timing: null }, unavailable: { timing: "No beat annotations." } },
          { label: "Filter", values: { rmse: 0, timing: null }, unavailable: { timing: "No beat annotations." } },
        ]}
      />
    </WorkspaceProvider>,
  );
  const cell = await screen.findByText("0.1235");
  expect(cell).toHaveAttribute("title", "0.123456789");
  expect(screen.getByText("uV")).toBeInTheDocument();
  expect(screen.getAllByText("n/a")).toHaveLength(2);
  expect(screen.getByText("No beat annotations.")).toBeInTheDocument();
  expect(screen.queryByText("unused")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "rmse" }));
  expect(screen.getByText(/Caution for rmse/)).toBeInTheDocument();
});
