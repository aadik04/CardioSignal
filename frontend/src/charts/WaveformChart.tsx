import type { Data, Layout, Shape } from "plotly.js";
import { useMemo } from "react";
import { useTheme } from "../hooks/useTheme";
import type { TraceData } from "../types/api";
import { amplitudeLabel } from "../utils/format";
import { Plot, type Range } from "./Plot";
import { axis, baseLayout, colour, escapeText } from "./theme";

export interface WavePanel {
  label: string;
  trace: TraceData;
  role: string;
  /** Vertical scale of its own, for quantities that are not amplitudes of the same kind. */
  ownScale?: boolean;
  /** Axis title of this panel. Without it, one title in the middle serves all panels. */
  axisTitle?: string;
}

/**
 * Time-domain signals, stacked with a common time axis and a common amplitude scale, or overlaid.
 *
 * Stacking is the default because overlaid noisy waveforms hide each other. The shared scale makes
 * amplitudes comparable by eye.
 */
export function WaveformChart({
  panels,
  unit,
  segment,
  range,
  onRange,
  overlay = false,
  beats,
  loading,
  panelHeight = 150,
  highlight = null,
  flagged,
}: {
  panels: WavePanel[];
  /** `null` when the panels have different units, which their labels then state. */
  unit: string | null;
  segment: Range;
  range: Range | null;
  onRange: (range: Range | null) => void;
  overlay?: boolean;
  beats?: number[] | null;
  loading?: boolean;
  panelHeight?: number;
  /** Interval to shade, for example the segment in use. */
  highlight?: Range | null;
  /** Intervals to mark as suspect. */
  flagged?: Range[];
}) {
  const theme = useTheme();
  const rows = overlay ? 1 : panels.length;
  const height = overlay ? 340 : rows * panelHeight + 64;
  const [low, high] = segment;
  const [from, to] = range ?? segment;

  const { data, layout } = useMemo(() => {
    const gap = rows > 1 ? 26 / (rows * panelHeight) : 0;
    const size = (1 - gap * (rows - 1)) / rows;
    const shared = panels.findIndex((panel) => !panel.ownScale);
    const data: Data[] = panels.map((panel, index) => ({
      type: "scattergl",
      mode: "lines",
      x: panel.trace.t,
      y: panel.trace.y,
      name: escapeText(panel.label),
      line: { color: colour(panel.role), width: 1.25 },
      connectgaps: false,
      xaxis: "x",
      yaxis: overlay || index === 0 ? "y" : (`y${index + 1}` as "y2"),
      hovertemplate: "%{y:.4g}",
    }));
    if (beats && beats.length > 0 && panels[0]) {
      const values = panels[0].trace.y.filter((value): value is number => value !== null);
      const top = values.reduce((a, b) => Math.max(a, b), -Infinity);
      const bottom = values.reduce((a, b) => Math.min(a, b), Infinity);
      data.push({
        type: "scattergl",
        mode: "markers",
        x: beats,
        y: beats.map(() => top + 0.08 * (top - bottom)),
        name: "Annotated beat",
        marker: { symbol: "triangle-down", size: 8, color: colour("ink-3") },
        hoverinfo: "skip",
        xaxis: "x",
        yaxis: "y",
      });
    }
    const layout: Partial<Layout> = {
      ...baseLayout(),
      hovermode: "x unified",
      dragmode: "zoom",
      margin: { l: 64, r: 16, t: overlay ? 34 : 22, b: 44 },
      showlegend: overlay && panels.length > 1,
      xaxis: {
        ...axis("Time (s)"),
        range: [from, to],
        minallowed: low,
        maxallowed: high,
        anchor: rows === 1 ? "y" : (`y${rows}` as "y2"),
        hoverformat: ".4f",
      },
      annotations: overlay
        ? []
        : panels.map((panel, index) => ({
            text: `<span style="color:${colour(panel.role)}">\u2501</span> ${escapeText(panel.label)}`,
            xref: "paper",
            yref: "paper",
            x: 0,
            y: 1 - index * (size + gap),
            xanchor: "left",
            yanchor: "bottom",
            showarrow: false,
            font: { size: 12, color: colour("ink") },
          })),
    };
    const band = ([x0, x1]: Range, role: string, opacity: number): Partial<Shape> => ({
      type: "rect",
      xref: "x",
      yref: "paper",
      x0,
      x1,
      y0: 0,
      y1: 1,
      line: { width: 0 },
      fillcolor: colour(role),
      opacity,
      layer: "below",
    });
    layout.shapes = [...(highlight ? [band(highlight, "accent", 0.1)] : []), ...(flagged ?? []).map((item) => band(item, "warn", 0.16))];
    // Hovering one panel shows the values of all panels at that time.
    (layout as Record<string, unknown>).hoversubplots = "axis";
    const titles = !overlay && panels.some((panel) => panel.axisTitle);
    for (let index = 0; index < rows; index += 1) {
      const top = 1 - index * (size + gap);
      const own = !overlay && panels[index]?.ownScale;
      (layout as Record<string, unknown>)[index === 0 ? "yaxis" : `yaxis${index + 1}`] = {
        ...axis(titles ? (panels[index]?.axisTitle ?? "") : index === Math.floor((rows - 1) / 2) ? (unit === null ? "Amplitude" : amplitudeLabel(unit)) : ""),
        domain: [Math.max(0, top - size), top],
        fixedrange: true,
        nticks: 5,
        ...(own || overlay || index === shared || shared < 0
          ? {}
          : { matches: shared === 0 ? "y" : `y${shared + 1}` }),
      };
    }
    return { data, layout };
    // The theme is a dependency because colours are resolved while building the figure.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [panels, unit, low, high, from, to, overlay, rows, beats, panelHeight, highlight, flagged, theme]);

  return <Plot data={data} layout={layout} height={height} loading={loading} onRange={onRange} label={`Waveforms: ${panels.map((panel) => panel.label).join(", ")}`} />;
}

/** States when the display is an envelope and not every sample. */
export function decimationNote(trace: TraceData | undefined): string | null {
  if (!trace?.decimated) return null;
  return `Display shows the minimum and maximum per pixel group (${trace.t.length.toLocaleString()} of ${trace.total_samples.toLocaleString()} samples). Zoom in to see every sample. Computations always use all samples.`;
}
