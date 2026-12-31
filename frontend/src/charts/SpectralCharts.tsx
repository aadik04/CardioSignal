import type { Data, Layout } from "plotly.js";
import { useMemo } from "react";
import { useTheme } from "../hooks/useTheme";
import type { ResponseView, Spectrogram } from "../types/api";
import { Plot } from "./Plot";
import { axis, baseLayout, colour, escapeText, sequentialScale } from "./theme";

export interface SpectrumLine {
  label: string;
  f: number[];
  values: number[];
  role: string;
}

/** Line spectra on a logarithmic or linear scale. */
export function SpectrumChart({
  lines,
  yTitle,
  log = true,
  loading,
  height = 300,
  maximumFrequency,
}: {
  lines: SpectrumLine[];
  yTitle: string;
  log?: boolean;
  loading?: boolean;
  height?: number;
  maximumFrequency: number;
}) {
  const theme = useTheme();
  const { data, layout } = useMemo(() => {
    const peak = lines.reduce((top, line) => line.values.reduce((a, b) => Math.max(a, b), top), 0);
    const data: Data[] = lines.map((line) => ({
      type: "scatter",
      mode: "lines",
      x: line.f,
      // A logarithmic axis has no place for zero.
      y: log ? line.values.map((value) => (value > 0 ? value : null)) : line.values,
      name: escapeText(line.label),
      line: { color: colour(line.role), width: 1.75 },
      hovertemplate: "%{y:.3g}",
    }));
    const layout: Partial<Layout> = {
      ...baseLayout(),
      hovermode: "x unified",
      showlegend: lines.length > 1,
      margin: { l: 72, r: 16, t: lines.length > 1 ? 34 : 12, b: 44 },
      xaxis: { ...axis("Frequency (Hz)"), range: [0, maximumFrequency], hoverformat: ".2f" },
      yaxis: {
        ...axis(yTitle),
        type: log ? "log" : "linear",
        exponentformat: "power",
        // 100 dB of range; anything lower is rounding residue.
        ...(log && peak > 0 ? { range: [Math.log10(peak) - 10, Math.log10(peak) + 0.4] } : { rangemode: "tozero" }),
      },
    };
    return { data, layout };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lines, yTitle, log, maximumFrequency, theme]);
  return <Plot data={data} layout={layout} height={height} loading={loading} label={`${yTitle} against frequency`} />;
}

export function spectrogramPeak(gram: Spectrogram): number {
  let peak = -Infinity;
  for (const row of gram.db) for (const value of row) if (value !== null && value > peak) peak = value;
  return peak;
}

export function SpectrogramChart({ data: gram, unit, loading, height = 380, peak: commonPeak }: {
  data: Spectrogram;
  unit: string;
  loading?: boolean;
  height?: number;
  /** Top of the colour scale, so that several spectrograms can share one. */
  peak?: number;
}) {
  const theme = useTheme();
  const { data, layout } = useMemo(() => {
    const peak = commonPeak ?? spectrogramPeak(gram);
    const data: Data[] = [
      {
        type: "heatmap",
        x: gram.t,
        y: gram.f,
        z: gram.db,
        zmin: peak - 80,
        zmax: peak,
        colorscale: sequentialScale(theme),
        colorbar: {
          title: { text: unit === "unknown" ? "dB re 1/Hz" : `dB re 1 ${unit}\u00b2/Hz`, side: "right" },
          outlinewidth: 0,
          thickness: 12,
        },
        hovertemplate: "%{x:.2f} s, %{y:.1f} Hz<br>%{z:.1f} dB<extra></extra>",
      },
    ];
    const layout: Partial<Layout> = {
      ...baseLayout(),
      xaxis: { ...axis("Time (s)"), showgrid: false },
      yaxis: { ...axis("Frequency (Hz)"), showgrid: false },
    };
    return { data, layout };
  }, [gram, unit, theme, commonPeak]);
  return <Plot data={data} layout={layout} height={height} loading={loading} label="Spectrogram" />;
}

/** Magnitude and phase of linear filters as two aligned panels. */
export function ResponseChart({ responses, roles, loading, nyquist }: { responses: ResponseView[]; roles: string[]; loading?: boolean; nyquist: number }) {
  const theme = useTheme();
  const { data, layout } = useMemo(() => {
    const data: Data[] = [];
    let shown = 0;
    responses.forEach((response, index) => {
      if (!response.available) return;
      shown += 1;
      const line = { color: colour(roles[index] ?? "s-6"), width: 1.75 };
      const name = escapeText(response.label);
      data.push({ type: "scatter", mode: "lines", x: response.f, y: response.magnitude_db, name, line, hovertemplate: "%{y:.2f} dB" });
      data.push({ type: "scatter", mode: "lines", x: response.f, y: response.phase_deg, name, line, showlegend: false, yaxis: "y2", hovertemplate: "%{y:.1f}\u00b0" });
    });
    const layout: Partial<Layout> = {
      ...baseLayout(),
      hovermode: "x unified",
      showlegend: shown > 1,
      margin: { l: 72, r: 16, t: shown > 1 ? 34 : 12, b: 44 },
      xaxis: { ...axis("Frequency (Hz)"), range: [0, nyquist], anchor: "y2", hoverformat: ".2f" },
      yaxis: { ...axis("Magnitude (dB)"), domain: [0.44, 1], range: [-80, 5] },
      yaxis2: { ...axis("Phase (\u00b0)"), domain: [0, 0.34] },
      shapes: [
        {
          type: "line",
          xref: "paper",
          x0: 0,
          x1: 1,
          y0: -3,
          y1: -3,
          line: { color: colour("ink-3"), width: 1, dash: "dot" },
          label: { text: "-3 dB", textposition: "end", font: { size: 10, color: colour("ink-3") } },
        },
      ],
    };
    (layout as Record<string, unknown>).hoversubplots = "axis";
    return { data, layout };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [responses, roles, nyquist, theme]);
  return <Plot data={data} layout={layout} height={400} loading={loading} label="Frequency response" />;
}
