import { Fragment, useState } from "react";
import { useWorkspace } from "../hooks/useWorkspace";
import type { MetricInfo, Metrics } from "../types/api";
import { number, unitLabel } from "../utils/format";
import { Formula } from "./Technical";

export const DIRECTION: Record<MetricInfo["better"], string> = {
  higher: "higher is better",
  lower: "lower is better",
  zero: "closer to 0 is better",
};

export const METRIC_GROUPS: Record<MetricInfo["requires"], string> = {
  reference: "Error against the reference",
  "reference+beats": "Shape of the beats",
  beats: "Beat detection",
  nothing: "Processing time",
};

export interface MetricColumn {
  label: string;
  values: Metrics;
  unavailable?: Record<string, string>;
  role?: string;
}

/** Definition of a metric, including what it cannot show. */
export function MetricExplanation({ metric }: { metric: MetricInfo }) {
  return (
    <div className="max-w-[80ch] space-y-1.5 text-[13px] text-ink-2">
      <div className="overflow-x-auto text-ink">
        <Formula tex={metric.formula} block />
      </div>
      <p>{metric.meaning}</p>
      <p>
        <span className="text-ink-3">Caution: </span>
        {metric.caution}
      </p>
    </div>
  );
}

/**
 * Exact metric values, one column per signal.
 *
 * No column is marked as the winner: the metrics measure different things, and a single segment
 * does not rank algorithms.
 */
export function MetricTable({ columns, unit }: { columns: MetricColumn[]; unit: string }) {
  const { catalogue } = useWorkspace();
  const [open, setOpen] = useState<string | null>(null);
  if (!catalogue) return null;
  const metrics = catalogue.metrics.filter((metric) => columns.some((column) => metric.id in column.values || column.unavailable?.[metric.id]));
  const reasons = new Set(columns.flatMap((column) => Object.values(column.unavailable ?? {})));
  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line text-left text-xs text-ink-2">
              <th scope="col" className="min-w-48 py-2 pr-4 pl-4 align-bottom font-medium">
                Metric
              </th>
              {columns.map((column) => (
                <th key={column.label} scope="col" className="min-w-30 px-3 py-2 text-right align-bottom font-medium">
                  <span className="inline-flex items-baseline gap-1.5 [&>span]:translate-y-[-3px]">
                    {column.role && <span aria-hidden className="h-0.5 w-3 shrink-0 rounded" style={{ background: `var(--${column.role})` }} />}
                    {column.label}
                  </span>
                </th>
              ))}
              <th scope="col" className="py-2 pr-4 pl-3 align-bottom font-medium">
                Direction
              </th>
            </tr>
          </thead>
          <tbody>
            {metrics.map((metric, index) => {
              const metricUnit = unitLabel(metric.unit, unit);
              return (
                <Fragment key={metric.id}>
                  {metric.requires !== metrics[index - 1]?.requires && (
                    <tr className="border-b border-line/60">
                      <th scope="colgroup" colSpan={columns.length + 2} className="pt-3 pr-4 pb-1 pl-4 text-left text-xs font-medium text-ink-2">
                        {METRIC_GROUPS[metric.requires]}
                      </th>
                    </tr>
                  )}
                  <tr className="border-b border-line/60">
                    <th scope="row" className="py-1.5 pr-4 pl-4 text-left font-normal">
                      <button type="button" aria-expanded={open === metric.id} onClick={() => setOpen(open === metric.id ? null : metric.id)} className="text-left underline decoration-line-strong decoration-dotted underline-offset-4 hover:text-accent">
                        {metric.name}
                      </button>
                      {metricUnit && <span className="ml-1.5 text-ink-3">{metricUnit}</span>}
                    </th>
                    {columns.map((column) => {
                      const value = column.values[metric.id];
                      const missing = value === null || value === undefined;
                      return (
                        <td key={column.label} title={missing ? column.unavailable?.[metric.id] : String(value)} className={`num px-3 py-1.5 text-right ${missing ? "text-ink-3" : ""}`}>
                          {missing ? "n/a" : number(value)}
                        </td>
                      );
                    })}
                    <td className="py-1.5 pr-4 pl-3 text-xs whitespace-nowrap text-ink-3">{DIRECTION[metric.better]}</td>
                  </tr>
                  {open === metric.id && (
                    <tr className="border-b border-line/60 bg-raised">
                      <td colSpan={columns.length + 2} className="px-4 py-3">
                        <MetricExplanation metric={metric} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      </div>
      {reasons.size > 0 && (
        <div className="px-4 py-3 text-xs text-ink-2">
          <p className="mb-1">Values marked n/a could not be computed:</p>
          <ul className="list-disc space-y-0.5 pl-4">
            {[...reasons].map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
