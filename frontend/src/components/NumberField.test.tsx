import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { NumberField, numberProblem, type NumberFieldProps } from "./NumberField";

function Harness({ start, onValue, ...props }: Partial<NumberFieldProps> & { start: number | null; onValue: (value: number | null) => void }) {
  const [value, setValue] = useState(start);
  return (
    <NumberField
      label="Cutoff"
      {...props}
      value={value}
      onChange={(next) => {
        setValue(next);
        onValue(next);
      }}
    />
  );
}

describe("numberProblem", () => {
  it.each([
    ["", {}, "Enter a number."],
    ["", { nullable: true }, null],
    ["abc", {}, "Enter a number, with a point as decimal separator."],
    ["0,5", {}, "Enter a number, with a point as decimal separator."],
    ["Infinity", {}, "Enter a number, with a point as decimal separator."],
    ["2.5", { integer: true }, "Enter a whole number."],
    ["0", { minimum: 0 }, null],
    ["0", { minimum: 0, exclusiveMinimum: true }, "Must be greater than 0."],
    ["11", { maximum: 10 }, "Must be at most 10."],
    ["1e-3", { minimum: 0 }, null],
    [" -.5 ", {}, null],
    ["0x10", {}, "Enter a number, with a point as decimal separator."],
    ["0b1", {}, "Enter a number, with a point as decimal separator."],
  ])("judges %j with %j", (text, limits, expected) => expect(numberProblem(text, limits)).toBe(expected));
});

it("keeps the last valid value and says so, instead of clamping", async () => {
  const onValue = vi.fn();
  render(<Harness start={40} maximum={100} onValue={onValue} />);
  const field = screen.getByLabelText("Cutoff");
  await userEvent.clear(field);
  await userEvent.type(field, "500");
  expect(onValue.mock.calls.map(([value]) => value)).toEqual([5, 50]);
  expect(field).toHaveValue("500");
  expect(field).toBeInvalid();
  expect(screen.getByText("Must be at most 100. Still using 50.")).toBeInTheDocument();
});

it("lets a decimal number be typed without losing characters", async () => {
  const onValue = vi.fn();
  render(<Harness start={1} onValue={onValue} />);
  const field = screen.getByLabelText("Cutoff");
  await userEvent.clear(field);
  await userEvent.type(field, "0.50");
  expect(field).toHaveValue("0.50");
  expect(onValue).toHaveBeenLastCalledWith(0.5);
});
