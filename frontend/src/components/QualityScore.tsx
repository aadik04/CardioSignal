import { Plus, RotateCcw, Trash2 } from "lucide-react";
import { useMemo } from "react";
import type { Range } from "../charts/Plot";
import { FeatureChart } from "../charts/FeatureChart";
import type { QualityFeatureInfo, QualityView, ScoreComponent, ScoreConfig, WindowScore } from "../types/api";
import { number } from "../utils/format";
import { NumberField } from "./NumberField";
import { Formula } from "./Technical";
import { Button, Checkbox, Details, IconButton, Notice, Panel, Select } from "./ui";

/** Every number behind the score can be changed. */
export function ScoreEditor({ value, onChange, preset, features }: {
  value: ScoreConfig | null;
  onChange: (value: ScoreConfig | null) => void;
  preset: ScoreConfig;
  features: QualityFeatureInfo[];
}) {
  const used = new Set(value?.components.map((item) => item.feature));
  const free = features.filter((item) => item.id !== "snr_db" && !used.has(item.id));
  const set = (components: ScoreComponent[]) => value && onChange({ ...value, components });
  return (
    <div className="space-y-3">
      <Checkbox label="Compute a combined score" checked={value !== null} onChange={(on) => onChange(on ? preset : null)} />
      {value && (
        <>
          <Select
            label="Combine by"
            value={value.combine}
            options={[{ value: "mean", label: "Weighted mean" }, { value: "lowest", label: "Lowest component" }]}
            onChange={(combine) => onChange({ ...value, combine })}
            help={value.combine === "mean" ? "Good properties can outweigh a poor one." : "One poor property decides. The weights have no effect."}
          />
          <Details summary={`Components (${value.components.length})`}>
            <div className="space-y-3">
              {value.components.map((item, index) => {
                const change = (part: Partial<ScoreComponent>) => set(value.components.map((other, i) => (i === index ? { ...other, ...part } : other)));
                const name = features.find((feature) => feature.id === item.feature)?.name ?? item.feature;
                return (
                  <fieldset key={item.feature} className="space-y-2 rounded border border-line bg-raised p-3">
                    <legend className="sr-only">{name}</legend>
                    <div className="flex items-center justify-between text-[13px]">
                      <span>{name}</span>
                      <IconButton label={`Remove ${name} from the score`} disabled={value.components.length === 1} onClick={() => set(value.components.filter((_, i) => i !== index))}>
                        <Trash2 size={15} aria-hidden />
                      </IconButton>
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      <NumberField label="Counts as 1" value={item.good} onChange={(good) => good !== null && change({ good })} />
                      <NumberField label="Counts as 0" value={item.poor} onChange={(poor) => poor !== null && change({ poor })} />
                      <NumberField label="Weight" value={item.weight} minimum={0} exclusiveMinimum maximum={1000} onChange={(weight) => weight !== null && change({ weight })} />
                    </div>
                    {item.good === item.poor && <Notice kind="error">The two values must differ.</Notice>}
                  </fieldset>
                );
              })}
              <div className="flex flex-wrap gap-2">
                <Button disabled={free.length === 0} onClick={() => free[0] && set([...value.components, { feature: free[0].id, good: 0, poor: 1, weight: 1 }])}>
                  <Plus size={14} aria-hidden />
                  Add component
                </Button>
                <Button variant="quiet" onClick={() => onChange(preset)}>
                  <RotateCcw size={14} aria-hidden />
                  Reset score
                </Button>
              </div>
              {free.length > 0 && value.components.length > 0 && (
                <Select
                  label="Indicator of the last component"
                  value={value.components.at(-1)!.feature}
                  options={[value.components.at(-1)!.feature, ...free.map((item) => item.id)].map((id) => ({ value: id, label: features.find((item) => item.id === id)?.name ?? id }))}
                  onChange={(feature) => set(value.components.map((item, index) => (index === value.components.length - 1 ? { ...item, feature } : item)))}
                />
              )}
            </div>
          </Details>
        </>
      )}
    </div>
  );
}

const NO_RULES: number[] = [];
/** A little more than 0 to 1, so that markers at the ends are not cut. */
const WHOLE_SCALE: Range = [-0.05, 1.05];

/** Several components can share the lowest quality. A perfect one is not a weakness. */
function isWeakest(score: WindowScore | null | undefined, feature: string): boolean {
  const quality = score?.qualities[feature];
  if (!score?.weakest || typeof quality !== "number" || quality >= 1) return false;
  return quality === score.qualities[score.weakest];
}

/** The score per window, always together with what it was made of. */
export function ScorePanel({ view, config, features, range, onRange, loading }: {
  view: QualityView;
  config: ScoreConfig;
  features: QualityFeatureInfo[];
  range: Range | null;
  onRange: (range: Range | null) => void;
  loading: boolean;
}) {
  const windows = useMemo(() => view.windows.map((window) => ({ ...window, flagged: null, features: { score: window.score?.value ?? null } })), [view]);
  const name = (id: string) => features.find((item) => item.id === id)?.name ?? id;
  const missing = [...new Set(view.windows.flatMap((window) => window.score?.missing ?? []))];
  const check = view.score_screening;
  return (
    <Panel title="Combined score">
      <div className="space-y-3">
        <Notice kind="warning">A heuristic for sorting windows of similar recordings. It is not a validated quality index and says nothing about the health of a person. The end points come from MIT-BIH recordings and may not suit others.</Notice>
        {missing.length > 0 && <Notice>Some windows have no score, because an indicator is unavailable: {missing.map(name).join(", ")}.</Notice>}
        {windows.some((window) => window.features.score !== null) && (
          <FeatureChart windows={windows} feature="score" title="Score (0 to 1)" thresholds={NO_RULES} limits={WHOLE_SCALE} segment={view.condition.segment_s} range={range} onRange={onRange} loading={loading} />
        )}
        <div className="overflow-x-auto text-[13px]">
          <Formula block tex={config.combine === "mean" ? "S = \\frac{\\sum_i w_i q_i}{\\sum_i w_i},\\qquad q_i = \\min\\bigl(1, \\max(0, \\tfrac{v_i - p_i}{g_i - p_i})\\bigr)" : "S = \\min_i q_i,\\qquad q_i = \\min\\bigl(1, \\max(0, \\tfrac{v_i - p_i}{g_i - p_i})\\bigr)"} />
        </div>
        {check && check.auc !== null && (
          <p className="text-[13px] text-ink-2">
            Against the true SNR, the score separates low-quality windows with AUC <span className="num">{check.auc.toFixed(3)}</span>. Compare this with the single indicators below.
          </p>
        )}
        <div className="max-h-80 overflow-auto">
          <table className="text-xs">
            <thead className="sticky top-0 bg-panel">
              <tr className="border-b border-line text-left text-ink-2">
                <th scope="col" className="py-2 pr-3 font-medium whitespace-nowrap">Window (s)</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">Score</th>
                {config.components.map((item) => (
                  <th key={item.feature} scope="col" className="min-w-24 px-3 py-2 text-right align-bottom font-medium">{name(item.feature)}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {view.windows.map((window) => (
                <tr key={window.start_s} className="border-b border-line/60">
                  <td className="num py-1 pr-3 whitespace-nowrap">{window.start_s.toFixed(2)}–{window.end_s.toFixed(2)}</td>
                  <td className="num px-3 py-1 text-right font-medium">{number(window.score?.value, 3)}</td>
                  {config.components.map((item) => (
                    <td key={item.feature} className={`num px-3 py-1 text-right ${isWeakest(window.score, item.feature) ? "text-warn" : ""}`}>{number(window.score?.qualities[item.feature], 3)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-ink-3">Columns show the quality of each component from 0 to 1. The weakest are highlighted.</p>
      </div>
    </Panel>
  );
}
