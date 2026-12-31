import type { Data, Layout } from "plotly.js";
import { useMemo } from "react";
import { useTheme } from "../hooks/useTheme";
import type { ConditionSummary, MetricInfo, SummaryKind, SummaryStatistics } from "../types/api";
import { BOX_MINIMUM, linePanels, typePanels, type ChartGroup, type ChartPanel } from "../utils/results";
import { Plot } from "./Plot";
import { axis, baseLayout, colour, escapeText, methodRole, SERIES } from "./theme";

const SYMBOLS = ["circle", "square", "diamond", "triangle-up", "triangle-down", "x"];
/** Beyond five methods the colour repeats, so the shape carries the identity. */
const symbol = (index: number) => SYMBOLS[index < 5 ? 0 : 1 + ((index - 5) % 5)]!;

type Point = { x: number; label: string; summary: SummaryStatistics };

function interval(points: Point[], stroke: string) {
  return {
    type: "data" as const,
    symmetric: false,
    array: points.map(({ summary }) => (summary.ci_high === null ? 0 : summary.ci_high - summary.mean)),
    arrayminus: points.map(({ summary }) => (summary.ci_low === null ? 0 : summary.mean - summary.ci_low)),
    color: stroke,
    thickness: 1.5,
    width: 4,
  };
}

function hover(name: string): string {
  return `${escapeText(name)}<br>%{text}<br>%{y:.4g}<extra></extra>`;
}

const describePoint = ({ label, summary }: Point) => `${escapeText(label)}, n = ${summary.n}`;

const LEVELS = [
  { name: "Unprocessed input", role: SERIES.input, value: (item: ConditionSummary) => item.input },
  { name: "Detector on the clean reference", role: SERIES.reference, value: (item: ConditionSummary) => item.detector },
];

/** Level of the unprocessed input, or of the detector on the clean reference, per condition. */
function levels(conditions: ConditionSummary[], width: number): Data[] {
  return LEVELS.flatMap(({ name, role, value }): Data[] => {
    const known = conditions.flatMap((item, x) => {
      const summary = value(item);
      return summary ? [{ x, label: item.noise_label, summary }] : [];
    });
    if (known.length === 0) return [];
    return [
      {
        type: "scatter",
        mode: "lines",
        name,
        line: { color: colour(role), width: 1.5, dash: "dash" },
        // Separate strokes, because neighbouring conditions are not connected.
        x: known.flatMap(({ x }) => [x - width / 2, x + width / 2, null]),
        y: known.flatMap(({ summary }) => [summary.mean, summary.mean, null]),
        text: known.flatMap((point) => [describePoint(point), describePoint(point), ""]),
        hovertemplate: hover(name),
      },
    ];
  });
}

function besideEachOther(conditions: ConditionSummary[], methods: string[], kind: SummaryKind): { data: Data[]; layout: Partial<Layout> } {
  const shown = methods.filter((method) => conditions.some((item) => item.methods.some((own) => own.method === method)));
  const step = Math.min(0.16, 0.8 / Math.max(shown.length, 1));
  const data: Data[] = shown.flatMap((method, position): Data[] => {
    const index = methods.indexOf(method);
    const stroke = colour(methodRole(index));
    const shift = (position - (shown.length - 1) / 2) * step;
    const items = conditions.flatMap((condition, place) => {
      const own = condition.methods.find((item) => item.method === method);
      return own?.summary ? [{ x: place + shift, label: condition.noise_label, summary: own.summary, values: own.values }] : [];
    });
    if (items.length === 0) return [];
    const name = escapeText(method);
    const common = { name, legendgroup: method, x: items.map((item) => item.x), text: items.map(describePoint) };
    if (kind === "bars") {
      return [{ ...common, type: "bar", textposition: "none", width: step * 0.85, y: items.map((item) => item.summary.mean), marker: { color: stroke }, error_y: interval(items, colour("ink-2")), hovertemplate: hover(method) }];
    }
    if (kind !== "box") {
      return [{ ...common, type: "scatter", mode: "markers", y: items.map((item) => item.summary.mean), marker: { color: stroke, size: 9, symbol: symbol(index) }, error_y: interval(items, stroke), hovertemplate: hover(method) }];
    }
    const boxes = items.filter((item) => item.values.length >= BOX_MINIMUM);
    const single = items.flatMap((item) =>
      item.values.map((entry, order) => ({ x: item.x + (item.values.length > 1 ? (order / (item.values.length - 1) - 0.5) * step * 0.5 : 0), y: entry.value, text: `${escapeText(item.label)}, ${escapeText(entry.unit)}` })),
    );
    const box = {
      type: "box", name, legendgroup: method, showlegend: false, hoverinfo: "skip", width: step * 0.75,
      x: boxes.map((item) => item.x), q1: boxes.map((item) => item.summary.q1), median: boxes.map((item) => item.summary.median), q3: boxes.map((item) => item.summary.q3),
      lowerfence: boxes.map((item) => item.summary.minimum), upperfence: boxes.map((item) => item.summary.maximum),
      line: { color: stroke, width: 1.5 }, fillcolor: "rgba(0,0,0,0)",
    } as unknown as Data; // The type definitions lack precomputed quartiles.
    const points: Data = { type: "scatter", mode: "markers", name, legendgroup: method, x: single.map((item) => item.x), y: single.map((item) => item.y), text: single.map((item) => item.text), marker: { color: stroke, size: 5, symbol: symbol(index), opacity: 0.8 }, hovertemplate: hover(method) };
    return boxes.length > 0 ? [box, points] : [points];
  });
  return {
    data: [...levels(conditions, Math.min(0.9, step * (shown.length + 0.6))), ...data],
    layout: {
      barmode: "overlay",
      xaxis: { ...axis(""), showgrid: false, tickmode: "array", tickvals: conditions.map((_, index) => index), ticktext: conditions.map((item) => escapeText(item.noise_label)),
        // Slanted towards the lower left, every label ends at its tick and none is left out.
        tickangle: conditions.length > 3 ? -35 : 0, range: [-0.5, conditions.length - 0.5] },
    },
  };
}

function overLevels(conditions: ConditionSummary[], methods: string[]): { data: Data[]; layout: Partial<Layout> } {
  const at = (item: ConditionSummary) => item.condition.target_snr_db ?? 0;
  const data: Data[] = methods.flatMap((method, index): Data[] => {
    const points = conditions.flatMap((item) => {
      const summary = item.methods.find((own) => own.method === method)?.summary;
      return summary ? [{ x: at(item), label: item.noise_label, summary }] : [];
    });
    if (points.length === 0) return [];
    const stroke = colour(methodRole(index));
    return [{ type: "scatter", mode: "lines+markers", name: escapeText(method), x: points.map((point) => point.x), y: points.map((point) => point.summary.mean), text: points.map(describePoint), line: { color: stroke, width: 2 }, marker: { color: stroke, size: 8, symbol: symbol(index) }, error_y: interval(points, stroke), hovertemplate: hover(method) }];
  });
  for (const { name, role, value } of LEVELS) {
    const points = conditions.flatMap((item) => {
      const summary = value(item);
      return summary ? [{ x: at(item), label: item.noise_label, summary }] : [];
    });
    if (points.length > 0) data.unshift({ type: "scatter", mode: "lines", name, x: points.map((point) => point.x), y: points.map((point) => point.summary.mean), text: points.map(describePoint), line: { color: colour(role), width: 1.5, dash: "dash" }, hovertemplate: hover(name) });
  }
  const definition = conditions[0]?.condition.snr_definition === "qrs_amplitude" ? "dB, QRS amplitude" : "dB";
  return { data, layout: { xaxis: { ...axis(`Target SNR of the input (${definition})`), tickmode: "array", tickvals: conditions.map(at) } } };
}

/** Range that shows every drawn value, so that panels next to each other can be compared. */
export function sharedRange(conditions: ConditionSummary[], kind: SummaryKind): [number, number] {
  const values = conditions.flatMap((item) => [
    ...item.methods.flatMap(({ summary, values: own }) => (summary ? (kind === "box" ? own.map((entry) => entry.value) : [summary.ci_low ?? summary.mean, summary.ci_high ?? summary.mean]) : [])),
    ...[item.input, item.detector].flatMap((summary) => (summary ? [summary.mean] : [])),
  ]);
  if (kind === "bars") values.push(0);
  const low = Math.min(...values);
  const high = Math.max(...values);
  const margin = 0.06 * (high - low) || Math.max(Math.abs(high) * 0.05, 1e-9);
  return [kind === "bars" && low === 0 ? 0 : low - margin, kind === "bars" && high === 0 ? 0 : high + margin];
}

function SummaryPlot({ panel, range, title, methods, kind, metric, loading }: { panel: ChartPanel; range: [number, number]; title: string; methods: string[]; kind: SummaryKind; metric: MetricInfo; loading: boolean }) {
  const theme = useTheme();
  const { data, layout } = useMemo(() => {
    const drawn = kind === "lines" ? overLevels(panel.conditions, methods) : besideEachOther(panel.conditions, methods, kind);
    const zero = kind === "bars" || metric.better === "zero" || metric.id === "snr_improvement_db";
    const layout: Partial<Layout> = {
      ...baseLayout(),
      showlegend: true,
      margin: { l: 72, r: 16, t: 40, b: 60 },
      ...drawn.layout,
      yaxis: { ...axis(title), range, zeroline: zero, zerolinecolor: colour("line-strong") },
    };
    return { data: drawn.data, layout };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [panel, methods, kind, metric, title, range[0], range[1], theme]);
  return (
    <div className="min-w-0">
      {panel.title && <h3 className="mb-1 text-[13px] font-medium">{panel.title}</h3>}
      <Plot data={data} layout={layout} height={420} loading={loading} label={`${metric.name}${panel.title ? `, ${panel.title}` : ""}`} />
    </div>
  );
}

/** One metric for conditions of the same category and unit. Panels share the vertical axis. */
export function SummaryChart({ group, metric, methods, kind, loading = false }: { group: ChartGroup; metric: MetricInfo; methods: string[]; kind: SummaryKind; loading?: boolean }) {
  const panels = useMemo(() => (kind === "lines" ? linePanels(group.conditions) : kind === "types" ? typePanels(group.conditions) : [{ title: "", conditions: group.conditions }]), [group, kind]);
  const range = useMemo(() => sharedRange(panels.flatMap((panel) => panel.conditions), kind), [panels, kind]);
  const title = group.unit ? `${metric.name} (${group.unit})` : metric.name;
  if (panels.length === 0) return <p className="text-[13px] text-ink-2">This kind of chart does not apply to these conditions.</p>;
  return (
    <div className={`grid gap-4 ${panels.length > 1 ? "xl:grid-cols-2" : ""}`}>
      {panels.map((panel) => (
        <SummaryPlot key={panel.title} panel={panel} range={range} title={title} methods={methods} kind={kind} metric={metric} loading={loading} />
      ))}
    </div>
  );
}
