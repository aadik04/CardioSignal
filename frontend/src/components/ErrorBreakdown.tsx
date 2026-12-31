import type { CompletedMethod } from "../types/api";
import { number } from "../utils/format";
import { Notice, Panel } from "./ui";

/** What remains of each noise type, and what the method itself distorts. */
export function ErrorBreakdown({ methods, roles, unit }: { methods: CompletedMethod[]; roles: Record<string, string>; unit: string }) {
  const known = methods.filter((method) => method.error_breakdown !== null);
  const sources = known[0]?.error_breakdown?.sources;
  if (!sources) return null;
  const split = known.filter((method) => method.error_breakdown?.available);
  return (
    <Panel title="Origin of the remaining error" flush aside={<span>RMS{unit === "unknown" ? "" : ` in ${unit}`} in the evaluation window</span>}>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line text-left text-xs text-ink-2">
              <th scope="col" className="min-w-48 py-2 pr-4 pl-4 font-medium">Signal</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Distortion of the ECG</th>
              {sources.map((source) => (
                <th key={source.type} scope="col" className="px-3 py-2 text-right font-medium">{source.name}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr className="border-b border-line/60">
              <th scope="row" className="py-1.5 pr-4 pl-4 text-left font-normal">Input</th>
              <td className="num px-3 py-1.5 text-right">0</td>
              {sources.map((source) => (
                <td key={source.type} className="num px-3 py-1.5 text-right" title={String(source.input_rms)}>{number(source.input_rms)}</td>
              ))}
            </tr>
            {split.map((method) => (
              <tr key={method.label} className="border-b border-line/60">
                <th scope="row" className="py-1.5 pr-4 pl-4 text-left font-normal">
                  <span className="inline-flex items-center gap-1.5">
                    <span aria-hidden className="h-0.5 w-3 shrink-0 rounded" style={{ background: `var(--${roles[method.label] ?? "s-6"})` }} />
                    {method.label}
                  </span>
                </th>
                <td className="num px-3 py-1.5 text-right" title={String(method.error_breakdown?.distortion_rms)}>{number(method.error_breakdown?.distortion_rms)}</td>
                {method.error_breakdown?.sources.map((source) => (
                  <td key={source.type} className="num px-3 py-1.5 text-right" title={String(source.output_rms)}>
                    {number(source.output_rms)}
                    {source.reduction_db !== null && <span className="ml-1.5 text-xs text-ink-3">{reduction(source.reduction_db)}</span>}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="space-y-2 px-4 py-3">
        {known.map((method) => method.error_breakdown?.reason && <Notice key={method.label}>{method.label}: {method.error_breakdown.reason}</Notice>)}
        <p className="text-xs text-ink-3">For linear methods the error is exactly the sum of these waveforms. Their RMS values do not add up, because the parts can be correlated. A delay counts as distortion.</p>
      </div>
    </Panel>
  );
}

function reduction(value: number): string {
  // Rounding residue of a complete cancellation has no meaningful level.
  if (value > 120) return "removed";
  return `${value < 0 ? "+" : "\u2212"}${Math.abs(value).toFixed(1)} dB`;
}
