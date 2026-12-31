import type { Data, Layout } from "plotly.js";
import { useMemo } from "react";
import { useTheme } from "../hooks/useTheme";
import type { QualityView } from "../types/api";
import { Plot, type Range } from "./Plot";
import { axis, baseLayout, colour } from "./theme";

/** One indicator per time window. Each bar spans its window; windows may overlap. */
export function FeatureChart({ windows, feature, title, threshold, segment, range, onRange, loading }: {
  windows: QualityView["windows"];
  feature: string;
  title: string;
  threshold: number | null;
  segment: Range;
  range: Range | null;
  onRange: (range: Range | null) => void;
  loading?: boolean;
}) {
  const theme = useTheme();
  const [low, high] = segment;
  const [from, to] = range ?? segment;
  const { data, layout } = useMemo(() => {
    const series = (flagged: boolean): Data => {
      const items = windows.filter((window) => (window.flagged === true) === flagged && typeof window.features[feature] === "number");
      return {
        type: "scatter",
        mode: "markers",
        name: flagged ? "Flagged" : "Not flagged",
        x: items.map((window) => (window.start_s + window.end_s) / 2),
        y: items.map((window) => window.features[feature] ?? null),
        error_x: { type: "data", symmetric: true, array: items.map((window) => (window.end_s - window.start_s) / 2), thickness: 2, width: 0, color: colour(flagged ? "warn" : "s-1") },
        marker: { size: 8, symbol: flagged ? "diamond" : "circle", color: colour(flagged ? "warn" : "s-1") },
        customdata: items.map((window) => `${window.start_s.toFixed(2)} to ${window.end_s.toFixed(2)} s`),
        hovertemplate: "%{customdata}<br>%{y:.4g}<extra></extra>",
      };
    };
    const anyFlag = windows.some((window) => window.flagged !== null);
    const layout: Partial<Layout> = {
      ...baseLayout(),
      showlegend: anyFlag,
      margin: { l: 64, r: 16, t: anyFlag ? 34 : 12, b: 44 },
      xaxis: { ...axis("Time (s)"), range: [from, to], minallowed: low, maxallowed: high },
      yaxis: { ...axis(title), fixedrange: true, nticks: 6 },
      shapes:
        threshold === null
          ? []
          : [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: threshold, y1: threshold, line: { color: colour("ink-2"), width: 1, dash: "dash" }, label: { text: "Rule threshold", textposition: "end", font: { size: 11, color: colour("ink-2") } } }],
    };
    return { data: anyFlag ? [series(false), series(true)] : [series(false)], layout };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [windows, feature, title, threshold, low, high, from, to, theme]);
  return <Plot data={data} layout={layout} height={250} loading={loading} onRange={onRange} label={`${title} per window`} />;
}
