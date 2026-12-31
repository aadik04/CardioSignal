import type { Data, Layout } from "plotly.js";
import { useMemo } from "react";
import { useTheme } from "../hooks/useTheme";
import type { SummaryView } from "../types/api";
import { unitLabel } from "../utils/format";
import { Plot } from "./Plot";
import { axis, baseLayout, colour, escapeText, methodRole } from "./theme";

const SYMBOLS = ["circle", "square", "diamond", "triangle-up", "triangle-down", "x"];

/** Mean and confidence interval of one metric per noise condition and method. */
export function SummaryChart({ summary, methods, signalUnit, loading }: { summary: SummaryView; methods: string[]; signalUnit: string; loading?: boolean }) {
  const theme = useTheme();
  const { data, layout } = useMemo(() => {
    const conditions = summary.conditions;
    const spread = Math.min(0.7, 0.12 * Math.max(methods.length - 1, 0));
    const data: Data[] = methods.map((method, index) => {
      const shift = methods.length > 1 ? (index / (methods.length - 1) - 0.5) * spread : 0;
      const points = conditions.flatMap((condition, position) => {
        const own = condition.methods.find((item) => item.method === method)?.summary;
        return own ? [{ position, own, label: condition.noise_label }] : [];
      });
      return {
        type: "scatter",
        mode: "markers",
        name: escapeText(method),
        x: points.map((point) => point.position + shift),
        y: points.map((point) => point.own.mean),
        text: points.map((point) => escapeText(point.label)),
        error_y: {
          type: "data",
          symmetric: true,
          array: points.map((point) => (point.own.ci_high === null ? 0 : point.own.ci_high - point.own.mean)),
          color: colour(methodRole(index)),
          thickness: 1.5,
          width: 4,
        },
        marker: {
          color: colour(methodRole(index)),
          size: 9,
          // Beyond five methods the colour repeats, so the shape carries the identity.
          symbol: SYMBOLS[index < 5 ? 0 : 1 + ((index - 5) % 5)],
        },
        hovertemplate: `${escapeText(method)}<br>%{text}<br>%{y:.4g}<extra></extra>`,
      };
    });
    const unit = unitLabel(summary.metric.unit, signalUnit);
    const layout: Partial<Layout> = {
      ...baseLayout(),
      showlegend: true,
      margin: { l: 72, r: 16, t: 40, b: 60 },
      xaxis: {
        ...axis(""),
        showgrid: false,
        tickmode: "array",
        tickvals: conditions.map((_, index) => index),
        ticktext: conditions.map((condition) => escapeText(condition.noise_label)),
        range: [-0.5, conditions.length - 0.5],
      },
      yaxis: axis(unit ? `${summary.metric.name} (${unit})` : summary.metric.name),
    };
    return { data, layout };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [summary, methods, signalUnit, theme]);
  return <Plot data={data} layout={layout} height={360} loading={loading} label={`${summary.metric.name} by method and condition`} />;
}
