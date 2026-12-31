import { describe, expect, it } from "vitest";
import { fixed, milliseconds, number, pValue, seconds, unitLabel } from "./format";

describe("number", () => {
  it.each([
    [0, "0"],
    [5.0342, "5.034"],
    [-0.093281, "-0.09328"],
    [1234.56, "1235"],
    [0.00012346, "1.235e-4"],
    [2_500_000, "2.500e+6"],
    [null, "–"],
    [undefined, "–"],
  ])("shows %s as %s", (value, text) => expect(number(value)).toBe(text));

  it("never shows a missing value as zero", () => expect(number(null)).not.toContain("0"));
});

describe("times and p-values", () => {
  it.each([
    [0, "0 s"],
    [30, "30 s"],
    [1.25, "1.25 s"],
    [119.5, "119.5 s"],
    [150, "2 min 30 s"],
    [240.4, "4 min 0.4 s"],
    [1805.6, "30 min 5.6 s"],
    [179.7, "2 min 59.7 s"],
    [179.9999, "3 min 0 s"],
    [119.9999, "2 min 0 s"],
  ])("shows %s seconds as %s", (value, text) => expect(seconds(value)).toBe(text));

  it("shows durations in milliseconds", () => {
    expect(milliseconds(0.0125)).toBe("12.5 ms");
    expect(milliseconds(null)).toBe("–");
  });

  it("does not claim a p-value of zero", () => {
    expect(pValue(0)).toBe("< 0.001");
    expect(pValue(0.0499)).toBe("0.050");
    expect(pValue(null)).toBe("–");
  });
});

it("replaces the placeholder unit by the unit of the recording", () => {
  expect(unitLabel("signal", "uV")).toBe("uV");
  expect(unitLabel("dB", "uV")).toBe("dB");
});

it.each([
  [-0.04, 1, "0.0"],
  [-0.05001, 1, "-0.1"],
  [-1e-13, 4, "0.0000"],
  [7, 1, "7.0"],
])("writes %d with %i decimals", (value, decimals, expected) => expect(fixed(value, decimals)).toBe(expected));
