import type { Data, Layout, Shape } from "plotly.js";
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

export type FrequencyScale = "linear" | "log";
export type GainScale = "full" | "passband";

/** Magnitude, phase and group delay of linear filters as three aligned panels. */
export function ResponseChart({ responses, roles, loading, nyquist, frequency = "linear", gain = "full" }: {
  responses: ResponseView[];
  roles: string[];
  loading?: boolean;
  nyquist: number;
  frequency?: FrequencyScale;
  /** The passband range shows ripple, which is invisible over 80 dB. */
  gain?: GainScale;
}) {
  const theme = useTheme();
  const { data, layout } = useMemo(() => {
    const data: Data[] = [];
    const marks: Partial<Shape>[] = [];
    let shown = 0;
    let peak = 0;
    responses.forEach((response, index) => {
      if (!response.available) return;
      shown += 1;
      peak = Math.max(peak, response.peak_gain_db);
      const line = { color: colour(roles[index] ?? "s-6"), width: 1.75 };
      const common = { type: "scatter", mode: "lines", x: response.f, name: escapeText(response.label), line } as const;
      data.push({ ...common, y: response.magnitude_db, hovertemplate: "%{y:.2f} dB" });
      data.push({ ...common, y: response.phase_deg, showlegend: false, yaxis: "y2", hovertemplate: "%{y:.1f}\u00b0" });
      if (response.group_delay_ms) data.push({ ...common, y: response.group_delay_ms, showlegend: false, yaxis: "y3", hovertemplate: "%{y:.2f} ms" });
      for (const mark of response.designs.flatMap((design) => design.marks))
        marks.push({
          type: "line",
          xref: "x",
          yref: "paper",
          x0: mark.frequency_hz,
          x1: mark.frequency_hz,
          y0: 0,
          y1: 1,
          line: { ...line, width: 1, dash: mark.kind === "notch" ? "dash" : "dot" },
          opacity: 0.55,
          layer: "below",
        });
    });
    const log = frequency === "log";
    // Three decades reach below every usual high-pass cutoff.
    const lowest = Math.max(0.01, nyquist / 1e4);
    const layout: Partial<Layout> = {
      ...baseLayout(),
      hovermode: "x unified",
      showlegend: shown > 1,
      margin: { l: 72, r: 16, t: shown > 1 ? 34 : 12, b: 44 },
      xaxis: {
        ...axis("Frequency (Hz)"),
        type: log ? "log" : "linear",
        range: log ? [Math.log10(lowest), Math.log10(nyquist)] : [0, nyquist],
        ...(log ? { dtick: 1 } : {}),
        anchor: "y3",
        hoverformat: ".3~f",
      },
      yaxis: { ...axis("Magnitude (dB)"), domain: [0.54, 1], range: [gain === "full" ? -80 : -4, Math.max(gain === "full" ? 5 : 1, peak + (gain === "full" ? 2 : 0.5))] },
      yaxis2: { ...axis("Phase (\u00b0)"), domain: [0.27, 0.48] },
      yaxis3: { ...axis("Delay (ms)"), domain: [0, 0.21] },
      shapes: [
        ...marks,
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
  }, [responses, roles, nyquist, frequency, gain, theme]);
  return <Plot data={data} layout={layout} height={540} loading={loading} label="Frequency response: magnitude, phase and group delay" />;
}
