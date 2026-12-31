import { expect, it } from "vitest";
import { uniqueLabel } from "./defaults";

it("numbers a label that is taken", () => {
  expect(uniqueLabel("A", [])).toBe("A");
  expect(uniqueLabel("A", ["A", "A (2)"])).toBe("A (3)");
});

it("stays within the length that the backend accepts", () => {
  const long = "x".repeat(120);
  const second = uniqueLabel(long, [long]);
  expect(second).toHaveLength(120);
  expect(second.endsWith(" (2)")).toBe(true);
  expect(uniqueLabel(long, [long, second]).endsWith(" (3)")).toBe(true);
});
