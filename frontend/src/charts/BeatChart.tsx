import type { Data, Layout } from "plotly.js";
import { useMemo } from "react";
import { useTheme } from "../hooks/useTheme";
import { amplitudeLabel } from "../utils/format";
import { Plot } from "./Plot";
import { axis, baseLayout, colour, escapeText, SERIES } from "./theme";

export interface BeatLine {
  label: string;
  t: number[];
  y: number[];
  role: string;
}

/** Average beats on one time and amplitude axis, each measured from its isoelectric level. */
export function BeatChart({ lines, unit, loading }: { lines: BeatLine[]; unit: string; loading?: boolean }) {
  const theme = useTheme();
  const { data, layout } = useMemo(() => {
    const data: Data[] = lines.map((line) => ({
      type: "scatter",
      mode: "lines",
      x: line.t.map((value) => value * 1000),
      y: line.y,
      name: escapeText(line.label),
      // The reference lies underneath and is wider, so that both stay visible where they agree.
      line: { color: colour(line.role), width: line.role === SERIES.reference ? 4 : 1.75 },
      opacity: line.role === SERIES.reference ? 0.45 : 1,
      hovertemplate: "%{y:.4g}",
    }));
    const layout: Partial<Layout> = {
      ...baseLayout(),
      hovermode: "x unified",
      showlegend: true,
      margin: { l: 64, r: 16, t: 34, b: 44 },
      xaxis: { ...axis("Time from the R peak of the reference (ms)"), hoverformat: ".1f" },
      yaxis: axis(amplitudeLabel(unit)),
    };
    return { data, layout };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lines, unit, theme]);
  return <Plot data={data} layout={layout} height={400} loading={loading} label={`Average beats: ${lines.map((line) => line.label).join(", ")}`} />;
}
