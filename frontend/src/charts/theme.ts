import type { Layout } from "plotly.js";
import type { Theme } from "../hooks/useTheme";

/** Read a colour role from the stylesheet. Plotly cannot resolve CSS variables itself. */
export function colour(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim() || "#888888";
}

export const SERIES = { reference: "s-reference", input: "s-input", noise: "s-noise" } as const;

/** Colour role of the n-th method. It follows the method, never its rank or visibility. */
export function methodRole(index: number): string {
  return index < 5 ? `s-${index + 1}` : "s-6";
}

/** Plotly renders a subset of HTML in labels; user text must not be interpreted. */
export function escapeText(text: string): string {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

export function baseLayout(): Partial<Layout> {
  const ink2 = colour("ink-2");
  return {
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "IBM Plex Sans, system-ui, sans-serif", size: 12, color: ink2 },
    margin: { l: 64, r: 16, t: 12, b: 44 },
    showlegend: false,
    hoverlabel: {
      bgcolor: colour("raised"),
      bordercolor: colour("line-strong"),
      font: { family: "IBM Plex Mono, monospace", size: 12, color: colour("ink") },
    },
    modebar: { bgcolor: "rgba(0,0,0,0)", color: colour("ink-3"), activecolor: colour("accent") },
    legend: { orientation: "h", x: 0, y: 1.02, yanchor: "bottom", font: { color: ink2 } },
  };
}

export function axis(title: string): Partial<Layout["xaxis"]> {
  return {
    title: { text: title, standoff: 8 },
    gridcolor: colour("grid"),
    linecolor: colour("line-strong"),
    zeroline: false,
    showline: true,
    ticks: "outside",
    ticklen: 4,
    tickcolor: colour("line-strong"),
    automargin: true,
  };
}

/** One hue from the surface (little power) to the strongest contrast (much power). */
export function sequentialScale(theme: Theme): [number, string][] {
  return theme === "dark"
    ? [[0, "#111820"], [0.25, "#0f4a96"], [0.5, "#2370cd"], [0.75, "#6aabf1"], [1, "#cce3fd"]]
    : [[0, "#ffffff"], [0.25, "#b6d5f8"], [0.5, "#6aabf1"], [0.75, "#2370cd"], [1, "#0e3d7e"]];
}
