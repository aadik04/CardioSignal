import type { MetricInfo } from "../types/api";
import { METRIC_GROUPS } from "./MetricTable";
import { Checkbox } from "./ui";

/** Choose metrics by group. Definitions are in the reference. */
export function MetricChoice({ metrics, chosen, onChange }: { metrics: MetricInfo[]; chosen: string[]; onChange: (chosen: string[]) => void }) {
  const groups = [...new Set(metrics.map((metric) => metric.requires))];
  return (
    <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
      {groups.map((group) => (
        <fieldset key={group}>
          <legend className="mb-1.5 text-xs text-ink-2">{METRIC_GROUPS[group]}</legend>
          <div className="space-y-1">
            {metrics
              .filter((metric) => metric.requires === group)
              .map((metric) => (
                <Checkbox
                  key={metric.id}
                  label={metric.name}
                  checked={chosen.includes(metric.id)}
                  onChange={(checked) => onChange(metrics.map((item) => item.id).filter((id) => (id === metric.id ? checked : chosen.includes(id))))}
                />
              ))}
          </div>
        </fieldset>
      ))}
    </div>
  );
}
