import type { CompletedMethod, DecisionRecord } from "../types/api";
import { number } from "../utils/format";
import { Details, Tag } from "./ui";

/** The decision records in the steps of a method, one per quality-aware step. */
export function decisionsOf(steps: CompletedMethod["steps"]): DecisionRecord[] {
  return steps.flatMap((step) => (step.diagnostics.decisions ? [step.diagnostics.decisions as DecisionRecord] : []));
}

/** Every segment with what was found, what was applied and why. */
export function DecisionTable({ record, start }: { record: DecisionRecord; start: number }) {
  const conditions = record.rules.flatMap((rule) => rule.conditions);
  const finding = (id: string) => record.rules.find((rule) => rule.id === id)?.finding ?? id;
  return (
    <div className="space-y-3">
      <p className="max-w-[80ch] text-[13px] text-ink-2">
        <span className="text-ink-3">Reference input: </span>
        {record.reference.reason}
        {record.reference.examination && ` ${record.reference.examination.findings.join(" ")}`}
      </p>
      <div className="max-h-[32rem] overflow-auto">
        <table className="w-full text-[13px]">
          <thead className="sticky top-0 bg-panel">
            <tr className="border-b border-line text-left text-xs text-ink-2">
              <th scope="col" className="py-2 pr-3 font-medium">Segment (s)</th>
              <th scope="col" className="px-3 py-2 font-medium">Found</th>
              <th scope="col" className="px-3 py-2 font-medium">Applied</th>
              <th scope="col" className="min-w-64 px-3 py-2 font-medium">Reason</th>
              <th scope="col" className="py-2 pl-3 text-right font-medium">RMS change</th>
            </tr>
          </thead>
          <tbody>
            {record.segments.map((segment) => (
              <tr key={segment.start_s} className="border-b border-line/60 align-top">
                <td className="num py-1.5 pr-3 whitespace-nowrap">{(start + segment.start_s).toFixed(1)}–{(start + segment.end_s).toFixed(1)}</td>
                <td className="px-3 py-1.5">{segment.findings.map(finding).join(", ") || <span className="text-ink-3">nothing</span>}</td>
                <td className="px-3 py-1.5">{segment.actions.length > 0 ? <span className="flex flex-wrap gap-1">{segment.actions.map((action) => <Tag key={action} tone="accent">{action}</Tag>)}</span> : <span className="text-ink-3">nothing</span>}</td>
                <td className="px-3 py-1.5 text-ink-2">
                  {segment.reasons.map((reason) => <p key={reason}>{reason}</p>)}
                  <Details summary="All indicators">
                    <table className="text-xs">
                      <thead>
                        <tr className="text-left text-ink-3">
                          <th scope="col" className="pr-4 font-medium">Indicator</th>
                          <th scope="col" className="pr-4 text-right font-medium">Limit</th>
                          <th scope="col" className="pr-4 text-right font-medium">Before</th>
                          <th scope="col" className="text-right font-medium">After</th>
                        </tr>
                      </thead>
                      <tbody>
                        {conditions.map((item) => (
                          <tr key={item.feature}>
                            <td className="pr-4">{item.name}{item.unit && ` (${item.unit})`}</td>
                            <td className="num pr-4 text-right">{number(item.above)}</td>
                            <td className="num pr-4 text-right">{number(segment.before[item.feature])}</td>
                            <td className="num text-right">{number(segment.after[item.feature])}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </Details>
                </td>
                <td className="num py-1.5 pl-3 text-right">{number(segment.change_rms)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** What the quality-aware methods decided for every segment, and why. */
export function DecisionLog({ methods, roles, start }: { methods: CompletedMethod[]; roles: Record<string, string>; start: number }) {
  return (
    <div className="space-y-6">
      {methods.flatMap((method) =>
        decisionsOf(method.steps).map((record, index) => (
          <section key={`${method.label} ${index}`} aria-label={`Decisions of ${method.label}`}>
            <h3 className="mb-2 flex flex-wrap items-center gap-2 text-[13px] font-medium">
              <span aria-hidden className="h-0.5 w-4 rounded" style={{ background: `var(--${roles[method.label] ?? "s-6"})` }} />
              {method.label}
              <span className="font-normal text-ink-2">
                {record.segments.filter((segment) => segment.actions.length > 0).length} of {record.segments.length} segments processed, overlap {record.overlap_s} s
              </span>
              {record.mode === "always" && <Tag tone="warning" title="A control for the experiment. The rules are evaluated but not used.">Same steps everywhere</Tag>}
            </h3>
            <DecisionTable record={record} start={start} />
          </section>
        )),
      )}
      <p className="text-xs text-ink-3">The limits are initial engineering choices. A lower indicator after processing shows less noise, not that the ECG was preserved. The error signals and the average beat show that.</p>
    </div>
  );
}
