import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Facts, PageHeader } from "./ui";

it("lists several facts of the same kind, such as the files of a WFDB record", () => {
  const errors = vi.spyOn(console, "error");
  render(<Facts items={[["Source file", "100.hea"], ["Source file", "100.dat"]]} />);
  expect(screen.getByText("100.hea")).toBeInTheDocument();
  expect(screen.getByText("100.dat")).toBeInTheDocument();
  expect(errors).not.toHaveBeenCalled();
});

it("names the page in the title of the browser tab", () => {
  const { rerender } = render(<PageHeader title="Signal Quality" lead="" />);
  expect(document.title).toBe("Signal Quality · CardioSignal");
  rerender(<PageHeader title="CardioSignal" lead="" />);
  expect(document.title).toBe("CardioSignal");
});
