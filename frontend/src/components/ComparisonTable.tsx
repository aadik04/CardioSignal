import { methodRole } from "../charts/theme";
import type { SummaryStatistics, SummaryView } from "../types/api";
import { number, unitLabel } from "../utils/format";
import { DIRECTION } from "./MetricTable";
import { ConditionName } from "./SummaryTable";

function Value({ summary, reason }: { summary: SummaryStatistics | null; reason?: string | null }) {
  if (!summary) return <td className="num px-3 py-1.5 text-right text-ink-3" title={reason ?? undefined}>n/a</td>;
  return (
    <td className="num px-3 py-1.5 text-right whitespace-nowrap" title={`Mean ${summary.mean}, n = ${summary.n}`}>
      {number(summary.mean)}
      {summary.sd !== null && <span className="text-ink-3"> ± {number(summary.sd, 2)}</span>}
    </td>
  );
}

/**
 * Methods against metrics on identical inputs, mean and standard deviation.
 *
 * No value is marked as the best one: the metrics measure different things.
 */
export function ComparisonTable({ analyses, methods }: { analyses: SummaryView[]; methods: string[] }) {
  const first = analyses[0];
  if (!first) return null;
  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line text-left align-bottom text-xs text-ink-2">
              <th scope="col" className="min-w-44 py-2 pr-3 pl-4 font-medium">Condition</th>
              <th scope="col" className="min-w-48 px-3 py-2 font-medium">Signal</th>
              {analyses.map(({ metric }) => (
                <th key={metric.id} scope="col" className="min-w-28 px-3 py-2 text-right font-medium">
                  {metric.name}
                  <span className="block font-normal text-ink-3">{DIRECTION[metric.better]}</span>
                </th>
              ))}
            </tr>
          </thead>
          {first.conditions.map((condition, place) => {
            const cells = analyses.map((analysis) => analysis.conditions[place]!);
            // Beat metrics judge the detector too, so its result on the clean signal belongs here.
            const detector = cells.some((item) => item.detector !== null);
            const units = analyses.map((analysis, index) => unitLabel(analysis.metric.unit, cells[index]!.signal_unit ?? "mixed units"));
            return (
              <tbody key={`${condition.noise_label}/${condition.category}`} className="border-b border-line">
                <tr className="border-b border-line/50 text-ink-2">
                  <th scope="rowgroup" rowSpan={condition.methods.length + (detector ? 2 : 1)} className="py-1.5 pr-3 pl-4 text-left align-top font-medium text-ink">
                    {/* The first metric may lack values that others have. */}
                    <ConditionName condition={cells.find((item) => item.unit !== null) ?? condition} />
                  </th>
                  <td className="px-3 py-1.5">Unprocessed input</td>
                  {cells.map((item, index) => (
                    <Value key={index} summary={item.input} reason={item.unavailable ?? "Not defined for the input."} />
                  ))}
                </tr>
                {detector && (
                  <tr className="border-b border-line/50 text-ink-2">
                    <td className="px-3 py-1.5">Detector on the clean reference</td>
                    {cells.map((item, index) => (
                      <Value key={index} summary={item.detector} reason="Applies to beat metrics only." />
                    ))}
                  </tr>
                )}
                {condition.methods.map((method, row) => (
                  <tr key={method.method} className="border-b border-line/50 last:border-b-0">
                    <td className="px-3 py-1.5">
                      <span className="inline-flex items-center gap-2">
                        <span aria-hidden className="h-0.5 w-3 shrink-0 rounded" style={{ background: `var(--${methodRole(methods.indexOf(method.method))})` }} />
                        {method.method}
                      </span>
                      {method.failed > 0 && <span className="block pl-5 text-xs text-warn">{method.failed} failed</span>}
                    </td>
                    {cells.map((item, index) => (
                      <Value key={index} summary={item.methods[row]?.summary ?? null} reason={item.unavailable ?? item.methods[row]?.reasons[0]} />
                    ))}
                  </tr>
                ))}
                <tr className="text-xs text-ink-3">
                  <td />
                  <td className="px-3 pb-1.5">Unit</td>
                  {units.map((unit, index) => (
                    <td key={index} className="px-3 pb-1.5 text-right">{unit || "none"}</td>
                  ))}
                </tr>
              </tbody>
            );
          })}
        </table>
      </div>
      <p className="px-4 py-2.5 text-xs text-ink-3">Mean ± standard deviation over the independent units that n counts. Point at a value for its full precision, or at n/a for the reason. No value is marked as best, because the metrics measure different things.</p>
    </div>
  );
}
