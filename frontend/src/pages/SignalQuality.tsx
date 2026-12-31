import { Plus, Trash2 } from "lucide-react";
import { useMemo, useState } from "react";
import { FeatureChart } from "../charts/FeatureChart";
import { SERIES } from "../charts/theme";
import { WaveformChart } from "../charts/WaveformChart";
import { ConditionSummary } from "../components/ConditionSummary";
import { LabLayout } from "../components/LabLayout";
import { NoRecording } from "../components/NoRecording";
import { NoiseSummary } from "../components/NoiseSummary";
import { NumberField } from "../components/NumberField";
import { ScoreEditor, ScorePanel } from "../components/QualityScore";
import { SegmentPicker } from "../components/SegmentPicker";
import { Formula } from "../components/Technical";
import { Button, ErrorNotice, Facts, IconButton, Loading, Notice, PageHeader, Panel, Select } from "../components/ui";
import { useKeys } from "../hooks/useKeys";
import { useRange } from "../hooks/useRange";
import { useRequest } from "../hooks/useRequest";
import { useWorkspace } from "../hooks/useWorkspace";
import { api } from "../services/api";
import type { QualityFeatureInfo, QualityRule, QualityView, ScoreConfig } from "../types/api";
import { number, unitLabel } from "../utils/format";

/** What an indicator measures, shows and misses. */
export function IndicatorNotes({ info }: { info: QualityFeatureInfo }) {
  return (
    <>
      <p>{info.meaning}</p>
      <p><span className="text-ink-3">Can detect: </span>{info.detects}</p>
      <p><span className="text-ink-3">Limitation: </span>{info.limitation}</p>
      {info.parameters && <p><span className="text-ink-3">Settings: </span>{info.parameters}</p>}
    </>
  );
}

function RuleEditor({ rules, onChange, features }: { rules: QualityRule[]; onChange: (rules: QualityRule[]) => void; features: QualityFeatureInfo[] }) {
  const rows = useKeys(rules.length);
  const change = (index: number, part: Partial<QualityRule>) => onChange(rules.map((rule, i) => (i === index ? { ...rule, ...part } : rule)));
  return (
    <div className="space-y-3">
      <p className="text-[13px] text-ink-2">A window is flagged if any rule applies. No thresholds are preset, because none is universally valid. They depend on the lead, device and purpose.</p>
      {rules.map((rule, index) => (
        <div key={rows.keys[index]} className="space-y-2 rounded border border-line bg-raised p-3">
          <div className="flex items-end gap-1">
            <div className="min-w-0 flex-1">
              <Select label={`Rule ${index + 1}: flag if`} value={rule.feature} options={features.map((item) => ({ value: item.id, label: item.name }))} onChange={(feature) => change(index, { feature })} />
            </div>
            <IconButton label={`Remove rule ${index + 1}`} onClick={() => (rows.remove(index), onChange(rules.filter((_, i) => i !== index)))}>
              <Trash2 size={15} aria-hidden />
            </IconButton>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Select label="Is" value={rule.operator} options={[{ value: "above", label: "above" }, { value: "below", label: "below" }]} onChange={(operator) => change(index, { operator })} />
            <NumberField label="Threshold" value={rule.threshold} onChange={(threshold) => threshold !== null && change(index, { threshold })} />
          </div>
        </div>
      ))}
      <Button onClick={() => onChange([...rules, { feature: "high_frequency_ratio", operator: "above", threshold: 0.1 }])} disabled={rules.length >= 20}>
        <Plus size={14} aria-hidden />
        Add rule
      </Button>
    </div>
  );
}

function Screening({ view, features, threshold }: { view: QualityView; features: QualityFeatureInfo[]; threshold: number }) {
  const rows = view.screening ?? [];
  const low = rows[0]?.n_low_quality ?? 0;
  const known = view.windows.filter((window) => window.noise_free || typeof window.features.snr_db === "number").length;
  const oneSided = rows.length > 0 && rows.every((row) => row.auc === null);
  const c = view.confusion;
  return (
    <Panel title="Which indicators recognise noisy windows?" flush>
      <div className="space-y-3 px-4 pt-3 text-[13px] text-ink-2">
        <p>
          A window counts as low quality if its true SNR is below {threshold} dB. {low} of {known} windows do.{known < view.windows.length && ` The other ${view.windows.length - known} have no SNR, because the reference is constant there.`} AUC 0.5 is chance, 1 is perfect separation.
        </p>
        {oneSided && <Notice>All windows fall on the same side of the SNR limit, so nothing can be separated. Change the limit, or restrict the noise to part of the segment with onset and duration.</Notice>}
      </div>
      <div className="overflow-x-auto pt-2">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line text-left text-xs text-ink-2">
              <th scope="col" className="py-2 pr-3 pl-4 font-medium">Indicator</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">AUC</th>
              <th scope="col" className="px-3 py-2 font-medium">Low quality has</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Rank correlation with SNR</th>
              <th scope="col" className="py-2 pr-4 pl-3 text-right font-medium">Windows</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.feature} className="border-b border-line/60">
                <td className="py-1.5 pr-3 pl-4">{features.find((item) => item.id === row.feature)?.name ?? row.feature}</td>
                <td className="num px-3 py-1.5 text-right">{row.auc === null ? "–" : row.auc.toFixed(3)}</td>
                <td className="px-3 py-1.5 text-ink-2">{row.direction ? `${row.direction === "high" ? "higher" : "lower"} values` : "–"}</td>
                <td className="num px-3 py-1.5 text-right">{number(row.spearman_with_snr, 3)}</td>
                <td className="num py-1.5 pr-4 pl-3 text-right">{row.n_windows}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="space-y-3 p-4">
        {c && (
          <div>
            <h3 className="mb-2 text-[13px] font-medium">Your rules against the SNR label</h3>
            <Facts
              items={[
                ["Low quality, flagged", String(c.true_flag)],
                ["Low quality, missed", String(c.missed)],
                ["Acceptable, flagged", String(c.false_flag)],
                ["Acceptable, passed", String(c.correct_pass)],
                ["Undecided", String(c.undecided)],
                ["Sensitivity", c.sensitivity === null ? "Not defined without low-quality windows" : number(c.sensitivity, 3)],
                ["Specificity", c.specificity === null ? "Not defined without acceptable windows" : number(c.specificity, 3)],
              ]}
            />
          </div>
        )}
        <Notice kind="warning">
          <ul className="space-y-1">
            {view.cautions.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </Notice>
      </div>
    </Panel>
  );
}

function WindowTable({ view, features, unit }: { view: QualityView; features: QualityFeatureInfo[]; unit: string }) {
  return (
    <div className="max-h-96 overflow-auto">
      <table className="text-xs">
        <thead className="sticky top-0 bg-panel">
          <tr className="border-b border-line text-left text-ink-2">
            <th scope="col" className="py-2 pr-3 pl-4 font-medium whitespace-nowrap">Window (s)</th>
            <th scope="col" className="px-3 py-2 font-medium">Flag</th>
            {features.map((item) => (
              <th key={item.id} scope="col" className="min-w-24 px-3 py-2 text-right align-bottom font-medium">
                {item.name}
                {unitLabel(item.unit, unit) && <span className="block font-normal text-ink-3">{unitLabel(item.unit, unit)}</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {view.windows.map((window) => (
            <tr key={window.start_s} className="border-b border-line/60">
              <td className="num py-1 pr-3 pl-4 whitespace-nowrap">{window.start_s.toFixed(2)}–{window.end_s.toFixed(2)}</td>
              <td className={`px-3 py-1 ${window.flagged ? "text-warn" : "text-ink-3"}`}>{window.flagged === null ? "–" : window.flagged ? "Flagged" : "Passed"}</td>
              {features.map((item) => (
                <td key={item.id} className="num px-3 py-1 text-right">
                  {item.id === "snr_db" && window.noise_free ? "no noise" : number(window.features[item.id])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function SignalQuality() {
  const { recording, selection, noise, noiseEnabled, seed, catalogue } = useWorkspace();
  const [config, setConfig] = useState({ window_s: 5, step_s: 2.5, mains_hz: 60 });
  const [rules, setRules] = useState<QualityRule[]>([]);
  const [limit, setLimit] = useState<number | null>(null);
  const [score, setScore] = useState<ScoreConfig | null>(null);
  const [feature, setFeature] = useState("high_frequency_ratio");
  const [range, setRange] = useRange(JSON.stringify(selection));
  const body = selection && { selection, noise: noiseEnabled ? noise : null, seed, config, rules, score, snr_threshold_db: limit };
  const request = useRequest(body && JSON.stringify(body), (signal) => api.quality(body!, signal), 250);
  const view = request.data;
  const features = catalogue?.quality_features ?? [];
  const info = features.find((item) => item.id === feature);
  const panels = useMemo(() => (view ? [{ label: view.condition.noise ? "Noisy signal" : "Signal", trace: view.condition.signal, role: SERIES.input }] : []), [view]);
  const flagged = useMemo(() => {
    // Overlapping windows are joined, otherwise their shades would add up.
    const joined: [number, number][] = [];
    for (const window of view?.windows ?? []) {
      if (!window.flagged) continue;
      const last = joined.at(-1);
      if (last && window.start_s <= last[1]) last[1] = Math.max(last[1], window.end_s);
      else joined.push([window.start_s, window.end_s]);
    }
    return joined;
  }, [view]);
  const unit = view?.condition.unit ?? "unknown";
  const thresholds = useMemo(() => [...new Set(rules.filter((item) => item.feature === feature).map((item) => item.threshold))], [rules, feature]);
  const valued = view?.windows.some((window) => typeof window.features[feature] === "number");

  return (
    <>
      <PageHeader title="Signal Quality" lead="Measure properties of the signal in time windows and test which of them reveal noise. An indicator describes the recording, not the health of a person." />
      {!recording ? (
        <NoRecording />
      ) : (
        <LabLayout
          controls={
            <>
              <Panel title="Input">
                <div className="space-y-4">
                  <SegmentPicker />
                  <NoiseSummary />
                </div>
              </Panel>
              <Panel title="Windows">
                <div className="grid grid-cols-2 gap-3">
                  <NumberField label="Length" unit="s" value={config.window_s} minimum={0.5} maximum={600} onChange={(value) => value !== null && setConfig({ ...config, window_s: value })} />
                  <NumberField label="Step" unit="s" value={config.step_s} minimum={0} exclusiveMinimum maximum={600} onChange={(value) => value !== null && setConfig({ ...config, step_s: value })} />
                  <NumberField label="Mains frequency" unit="Hz" value={config.mains_hz} minimum={0} exclusiveMinimum maximum={1000} onChange={(value) => value !== null && setConfig({ ...config, mains_hz: value })} />
                </div>
              </Panel>
              <Panel title="Flagging rules">
                <RuleEditor rules={rules} onChange={setRules} features={features.filter((item) => item.id !== "snr_db")} />
              </Panel>
              {catalogue && (
                <Panel title="Combined score">
                  <ScoreEditor value={score} onChange={setScore} preset={catalogue.quality_score} features={features} />
                </Panel>
              )}
              <Panel title="Check against the true SNR">
                <NumberField label="Low quality below" unit="dB" value={limit} nullable emptyText="off" onChange={setLimit} help="Needs a clean reference: a synthetic signal, added noise or a paired clean recording. Choose the limit that matters for your question." />
              </Panel>
            </>
          }
        >
          <ErrorNotice error={request.error} />
          {!view && request.loading && <Loading>Measuring windows</Loading>}
          {view && (
            <>
              <Panel>
                <ConditionSummary condition={view.condition} />
              </Panel>
              <Panel title="Signal" aside={flagged.length > 0 && <span>Flagged windows are shaded</span>}>
                <WaveformChart panels={panels} unit={unit} segment={view.condition.segment_s} range={range} onRange={setRange} loading={request.loading} panelHeight={190} flagged={flagged} />
              </Panel>
              <Panel title="Indicator over time">
                <div className="space-y-3">
                  <div className="max-w-80">
                    <Select label="Indicator" value={feature} options={features.map((item) => ({ value: item.id, label: item.name }))} onChange={setFeature} />
                  </div>
                  {valued ? (
                    <FeatureChart
                      windows={view.windows}
                      feature={feature}
                      title={info ? `${info.name}${unitLabel(info.unit, unit) ? ` (${unitLabel(info.unit, unit)})` : ""}` : feature}
                      thresholds={thresholds}
                      segment={view.condition.segment_s}
                      range={range}
                      onRange={setRange}
                      loading={request.loading}
                    />
                  ) : (
                    <Notice>
                      {feature === "snr_db"
                        ? "The true SNR is known only when noise has been added to a reference."
                        : `No window has a value.${info && info.minimum_window_s > config.window_s ? ` This indicator needs windows of at least ${info.minimum_window_s} s.` : ""}`}
                    </Notice>
                  )}
                  {info && (
                    <div className="max-w-[80ch] space-y-1.5 text-[13px] text-ink-2">
                      <div className="overflow-x-auto text-ink">
                        <Formula tex={info.formula} block />
                      </div>
                      <IndicatorNotes info={info} />
                    </div>
                  )}
                </div>
              </Panel>
              {score && view.windows[0]?.score && <ScorePanel view={view} config={score} features={features} range={range} onRange={setRange} loading={request.loading} />}
              {view.screening && limit !== null && <Screening view={view} features={features} threshold={limit} />}
              <Panel title="All windows" flush>
                <WindowTable view={view} features={features} unit={unit} />
              </Panel>
            </>
          )}
        </LabLayout>
      )}
    </>
  );
}
