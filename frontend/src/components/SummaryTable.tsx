import { methodRole } from "../charts/theme";
import type { SummaryView } from "../types/api";
import { number, unitLabel } from "../utils/format";
import { DIRECTION } from "./MetricTable";

/** Statistics over independent units for every condition and method. */
export function SummaryTable({ summary, methods, signalUnit = "signal unit" }: { summary: SummaryView; methods: string[]; signalUnit?: string }) {
  const unit = unitLabel(summary.metric.unit, signalUnit);
  const cell = "num px-3 py-1.5 text-right";
  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line text-left text-xs text-ink-2">
              <th scope="col" className="py-2 pr-3 pl-4 font-medium">Condition</th>
              <th scope="col" className="px-3 py-2 font-medium">Method</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">n</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Mean</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">SD</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">{Math.round(summary.confidence * 100)}% CI of the mean</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Median</th>
              <th scope="col" className="py-2 pr-4 pl-3 text-right font-medium">Range</th>
            </tr>
          </thead>
          {summary.conditions.map((condition) => (
            <tbody key={condition.noise_label} className="border-b border-line">
              {condition.methods.map((item, index) => {
                const s = item.summary;
                return (
                  <tr key={item.method} className="border-b border-line/50 last:border-b-0">
                    {index === 0 && (
                      <th scope="rowgroup" rowSpan={condition.methods.length} className="py-1.5 pr-3 pl-4 text-left align-top font-medium">
                        {condition.noise_label}
                        <span className="block text-xs font-normal text-ink-3">
                          {condition.unit ? `n counts ${condition.unit}s` : "no values"}
                        </span>
                      </th>
                    )}
                    <td className="px-3 py-1.5">
                      <span className="inline-flex items-center gap-2">
                        <span aria-hidden className="h-0.5 w-3 shrink-0 rounded" style={{ background: `var(--${methodRole(methods.indexOf(item.method))})` }} />
                        {item.method}
                      </span>
                      {(item.failed > 0 || item.without_value > 0) && (
                        <span className="block pl-5 text-xs text-warn">
                          {[item.failed > 0 && `${item.failed} failed`, item.without_value > 0 && `${item.without_value} without value`].filter(Boolean).join(", ")}
                        </span>
                      )}
                    </td>
                    <td className={cell}>{s?.n ?? 0}</td>
                    <td className={cell} title={s ? String(s.mean) : undefined}>{number(s?.mean)}</td>
                    <td className={cell}>{number(s?.sd)}</td>
                    <td className={`${cell} whitespace-nowrap`}>{s && s.ci_low !== null ? `${number(s.ci_low)} to ${number(s.ci_high)}` : "–"}</td>
                    <td className={cell}>{number(s?.median)}</td>
                    <td className={`${cell} pr-4 whitespace-nowrap`}>{s ? `${number(s.minimum)} to ${number(s.maximum)}` : "–"}</td>
                  </tr>
                );
              })}
            </tbody>
          ))}
        </table>
      </div>
      <p className="px-4 py-2.5 text-xs text-ink-3">
        {summary.metric.name}
        {unit && ` in ${unit}`}, {DIRECTION[summary.metric.better]}. Seeds are averaged within each recording before the statistics.
      </p>
    </div>
  );
}
