import { useWorkspace } from "../hooks/useWorkspace";
import type { ExperimentOverview } from "../types/api";
import { levelKey, NO_DATASET, NO_FILTER, NO_LEVEL, NO_NOISE, type ResultFilter } from "../utils/results";
import { Button, Panel } from "./ui";

interface Option {
  value: string;
  label: string;
}

const chip = (pressed: boolean) =>
  `min-h-7 rounded border px-2 text-xs transition-colors ${pressed ? "border-accent/60 bg-accent-soft text-accent" : "border-line text-ink-2 hover:border-line-strong hover:text-ink"}`;

/** Values that can be switched on one by one. Without a choice, all of them count. */
function Choice({ label, options, chosen, onChange }: { label: string; options: Option[]; chosen: string[]; onChange: (chosen: string[]) => void }) {
  if (options.length < 2) return null;
  return (
    <div role="group" aria-label={label} className="grid gap-x-4 gap-y-1 sm:grid-cols-[104px_minmax(0,1fr)]">
      <span className="pt-1.5 text-xs text-ink-2">{label}</span>
      <div className="flex max-h-28 flex-wrap gap-1.5 overflow-y-auto">
        <button type="button" aria-pressed={chosen.length === 0} onClick={() => onChange([])} className={chip(chosen.length === 0)}>
          All
        </button>
        {options.map(({ value, label: name }) => {
          const pressed = chosen.includes(value);
          return (
            <button key={value} type="button" aria-pressed={pressed} onClick={() => onChange(pressed ? chosen.filter((item) => item !== value) : [...chosen, value])} className={chip(pressed)}>
              {name}
            </button>
          );
        })}
      </div>
    </div>
  );
}

const distinct = (options: Option[]) => [...new Map(options.map((item) => [item.value, item])).values()];

/** Restrict the statistics to some of the runs. What is filtered out does not enter them. */
export function ResultFilters({ overview, methods, filter, onChange }: { overview: ExperimentOverview; methods: string[]; filter: ResultFilter; onChange: (filter: ResultFilter) => void }) {
  const { catalogue } = useWorkspace();
  const typeName = (id: string) => catalogue?.noise_models.find((item) => item.id === id)?.name ?? id;
  const types = distinct(overview.conditions.flatMap((item) => (item.types.length > 0 ? item.types.map((type) => ({ value: type, label: typeName(type) })) : [{ value: NO_NOISE, label: "No added noise" }])));
  const levels = distinct(overview.conditions.map((item) => ({ value: levelKey(item.target_snr_db), label: item.target_snr_db === null ? "No target" : `${item.target_snr_db} dB` }))).toSorted((a, b) => (a.value === NO_LEVEL ? 1 : b.value === NO_LEVEL ? -1 : Number(b.value) - Number(a.value)));
  const datasets = distinct(overview.recordings.map((item) => ({ value: item.dataset ?? NO_DATASET, label: item.dataset ?? "No database" })));
  const set = (part: Partial<ResultFilter>) => onChange({ ...filter, ...part });
  const active = Object.values(filter).some((chosen: string[]) => chosen.length > 0);
  return (
    <Panel title="Filter" aside={active && <Button variant="quiet" onClick={() => onChange(NO_FILTER)}>Reset</Button>}>
      <div className="space-y-2.5">
        <Choice label="Algorithm" options={methods.map((label) => ({ value: label, label }))} chosen={filter.methods} onChange={(chosen) => set({ methods: chosen })} />
        <Choice label="Noise type" options={types} chosen={filter.types} onChange={(chosen) => set({ types: chosen })} />
        <Choice label="Target SNR" options={levels} chosen={filter.levels} onChange={(chosen) => set({ levels: chosen })} />
        <Choice label="Condition" options={distinct(overview.conditions.map((item) => ({ value: item.label, label: item.label })))} chosen={filter.conditions} onChange={(conditions) => set({ conditions })} />
        <Choice label="Dataset" options={datasets} chosen={filter.datasets} onChange={(chosen) => set({ datasets: chosen })} />
        <Choice label="Recording" options={distinct(overview.recordings.map((item) => ({ value: item.id, label: item.name })))} chosen={filter.recordings} onChange={(recordings) => set({ recordings })} />
        <p className="text-xs text-ink-3">Runs that are filtered out do not enter the statistics. A noise type also selects the mixtures that contain it.</p>
      </div>
    </Panel>
  );
}
