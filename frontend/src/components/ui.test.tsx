import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Facts } from "./ui";

it("lists several facts of the same kind, such as the files of a WFDB record", () => {
  const errors = vi.spyOn(console, "error");
  render(<Facts items={[["Source file", "100.hea"], ["Source file", "100.dat"]]} />);
  expect(screen.getByText("100.hea")).toBeInTheDocument();
  expect(screen.getByText("100.dat")).toBeInTheDocument();
  expect(errors).not.toHaveBeenCalled();
});
