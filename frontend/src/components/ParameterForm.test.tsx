import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { spec } from "../test/backend";
import { ParameterForm } from "./ParameterForm";

const SPECS = [
  spec({ name: "band", label: "Response type", kind: "choice", default: "lowpass", choices: ["lowpass", "bandpass"] }),
  spec({ name: "low_hz", label: "Lower cutoff", kind: "float", default: 0.5, visible_when: { band: ["bandpass"] } }),
  spec({ name: "level", label: "Level", kind: "int", default: null, nullable: true }),
  spec({ name: "keep", label: "Keep approximation", kind: "bool", default: true }),
];

it("shows defaults and hides parameters without effect", () => {
  const { rerender } = render(<ParameterForm specs={SPECS} values={{}} onChange={() => undefined} />);
  expect(screen.getByLabelText("Response type")).toHaveValue("lowpass");
  expect(screen.getByLabelText("Keep approximation")).toBeChecked();
  expect(screen.getByLabelText("Level")).toHaveAttribute("placeholder", "automatic");
  expect(screen.queryByLabelText("Lower cutoff")).not.toBeInTheDocument();
  rerender(<ParameterForm specs={SPECS} values={{ band: "bandpass" }} onChange={() => undefined} />);
  expect(screen.getByLabelText("Lower cutoff")).toHaveValue("0.5");
});

it("reports changes without touching other parameters", async () => {
  const onChange = vi.fn();
  render(<ParameterForm specs={SPECS} values={{ level: 3 }} onChange={onChange} />);
  await userEvent.selectOptions(screen.getByLabelText("Response type"), "bandpass");
  expect(onChange).toHaveBeenLastCalledWith({ level: 3, band: "bandpass" });
  await userEvent.click(screen.getByLabelText("Keep approximation"));
  expect(onChange).toHaveBeenLastCalledWith({ level: 3, keep: false });
  await userEvent.clear(screen.getByLabelText("Level"));
  expect(onChange).toHaveBeenLastCalledWith({ level: null });
});

it("folds named groups and restores only their defaults", async () => {
  const onChange = vi.fn();
  const grouped = [...SPECS, spec({ name: "p_width", label: "P width", kind: "float", default: 22, group: "Waveform shape" })];
  render(<ParameterForm specs={grouped} values={{ level: 3, p_width: 30 }} onChange={onChange} />);
  expect(screen.getByText("Waveform shape (1 changed)")).toBeInTheDocument();
  await userEvent.click(screen.getByText("Waveform shape (1 changed)"));
  await userEvent.click(screen.getByRole("button", { name: "Restore defaults" }));
  expect(onChange).toHaveBeenLastCalledWith({ level: 3 });
});
