import { createRequire } from "node:module";
import { render, screen } from "@testing-library/react";
import katex from "katex";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { Markdown } from "./Markdown";

const show = (text: string) => render(<MemoryRouter><Markdown>{text}</Markdown></MemoryRouter>);

describe("Markdown", () => {
  it("renders formulas, tables and links between documents", () => {
    const { container } = show(
      "Inline $f_s/2$.\n\n$$\n\\frac{1}{2}\n$$\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\n[Metrics](evaluation_metrics.md)",
    );
    expect(container.querySelectorAll(".katex")).toHaveLength(2);
    expect(container.querySelectorAll(".katex-display")).toHaveLength(1);
    expect(container.querySelector(".katex-error")).toBeNull();
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Metrics" })).toHaveAttribute("href", "/documentation/evaluation_metrics");
  });

  it("gives headings the anchors that links refer to", () => {
    const { container } = show("## 2.1 The `SNR` (in dB)\n\n[here](#21-the-snr-in-db) [there](algorithms.md#wavelet)");
    expect(container.querySelector("h2")).toHaveAttribute("id", "21-the-snr-in-db");
    expect(screen.getByRole("link", { name: "here" }).getAttribute("href")).toMatch(/#21-the-snr-in-db$/);
    expect(screen.getByRole("link", { name: "there" })).toHaveAttribute("href", "/documentation/algorithms#wavelet");
  });

  it("does not render raw HTML", () => {
    const { container } = show('<img src="x" onerror="alert(1)">');
    expect(container.querySelector("img")).toBeNull();
  });

  it("uses the KaTeX version that the stylesheet belongs to", () => {
    // Class names change between versions. A second copy would lay formulas out wrongly.
    const plugin = createRequire(createRequire(import.meta.url).resolve("rehype-katex"));
    expect((plugin("katex") as typeof katex).version).toBe(katex.version);
  });
});
