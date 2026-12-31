import { methodRole } from "../charts/theme";
import { useWorkspace } from "../hooks/useWorkspace";
import type { ConditionSummary, SummaryStatistics, SummaryView } from "../types/api";
import { number, unitLabel } from "../utils/format";
import { DIRECTION } from "./MetricTable";

const cell = "num px-3 py-1.5 text-right whitespace-nowrap";

function Numbers({ summary }: { summary: SummaryStatistics | null }) {
  const span = (low: number | null | undefined, high: number | null | undefined) => (low === null || low === undefined ? "–" : `${number(low)} to ${number(high)}`);
  return (
    <>
      <td className={cell}>{summary?.n ?? 0}</td>
      <td className={cell} title={summary ? String(summary.mean) : undefined}>{number(summary?.mean)}</td>
      <td className={cell}>{number(summary?.sd)}</td>
      <td className={cell}>{span(summary?.ci_low, summary?.ci_high)}</td>
      <td className={cell}>{number(summary?.median)}</td>
      <td className={cell}>{span(summary?.q1, summary?.q3)}</td>
      <td className={`${cell} pr-4`}>{span(summary?.minimum, summary?.maximum)}</td>
    </>
  );
}

/** Name of a condition with its category of evidence and what `n` counts. */
export function ConditionName({ condition }: { condition: ConditionSummary }) {
  const { catalogue } = useWorkspace();
  const category = catalogue?.evidence_categories[condition.category];
  return (
    <>
      {condition.noise_label}
      {category && <span className="block text-xs font-normal text-ink-3" title={category.explanation}>{category.name}</span>}
      <span className="block text-xs font-normal text-ink-3">{condition.unit ? `n counts ${condition.unit}s` : "no values"}</span>
      {condition.window_snr_db && (
        <span className="block text-xs font-normal text-ink-3" title="Power definition, inside the evaluation window. The target can refer to another definition or interval.">
          Input SNR {condition.window_snr_db[0].toFixed(1)}{condition.window_snr_db[1].toFixed(1) !== condition.window_snr_db[0].toFixed(1) && ` to ${condition.window_snr_db[1].toFixed(1)}`} dB
        </span>
      )}
    </>
  );
}

/** Statistics over independent units for every condition and method. */
export function SummaryTable({ summary, methods }: { summary: SummaryView; methods: string[] }) {
  const units = new Set(summary.conditions.map((item) => item.signal_unit ?? "mixed units"));
  const [only] = units;
  const unit = unitLabel(summary.metric.unit, units.size === 1 && only && only !== "unknown" ? only : "signal units");
  const reasons = [...new Set(summary.conditions.flatMap((item) => [...(item.unavailable ? [item.unavailable] : []), ...item.methods.flatMap((method) => method.reasons)]))];
  return (
    <div>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line text-left text-xs text-ink-2">
              <th scope="col" className="min-w-44 py-2 pr-3 pl-4 font-medium">Condition</th>
              <th scope="col" className="min-w-48 px-3 py-2 font-medium">Signal</th>
              {["n", "Mean", "SD", `${Math.round(summary.confidence * 100)}% CI of the mean`, "Median", "Quartiles", "Range"].map((name, index) => (
                <th key={name} scope="col" className={`px-3 py-2 text-right font-medium ${index === 6 ? "pr-4" : ""}`}>{name}</th>
              ))}
            </tr>
          </thead>
          {summary.conditions.map((condition) => {
            const before = [
              { name: "Unprocessed input", role: "s-input", summary: condition.input },
              { name: "Detector on the clean reference", role: "s-reference", summary: condition.detector },
            ].filter((row) => row.summary !== null);
            const heading = (
              <th scope="rowgroup" rowSpan={before.length + condition.methods.length} className="py-1.5 pr-3 pl-4 text-left align-top font-medium">
                <ConditionName condition={condition} />
              </th>
            );
            return (
              <tbody key={`${condition.noise_label}/${condition.category}`} className="border-b border-line">
                {before.map((row, index) => (
                  <tr key={row.name} className="border-b border-line/50 text-ink-2">
                    {index === 0 && heading}
                    <td className="px-3 py-1.5">
                      <span className="inline-flex items-center gap-2">
                        <span aria-hidden className="h-0.5 w-3 shrink-0 rounded" style={{ background: `var(--${row.role})` }} />
                        {row.name}
                      </span>
                    </td>
                    <Numbers summary={row.summary} />
                  </tr>
                ))}
                {condition.methods.map((item, index) => (
                  <tr key={item.method} className="border-b border-line/50 last:border-b-0">
                    {index === 0 && before.length === 0 && heading}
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
                    <Numbers summary={item.summary} />
                  </tr>
                ))}
              </tbody>
            );
          })}
        </table>
      </div>
      <div className="space-y-1 px-4 py-2.5 text-xs text-ink-3">
        <p>
          {summary.metric.name}
          {unit && ` in ${unit}`}, {DIRECTION[summary.metric.better]}. Seeds and segments are averaged within each independent recording before the statistics.
        </p>
        {reasons.map((reason) => (
          <p key={reason}>Missing values: {reason}</p>
        ))}
      </div>
    </div>
  );
}
