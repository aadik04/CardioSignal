import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { SummaryChart } from "../charts/SummaryChart";
import { ExperimentStatus, isActive } from "../components/ExperimentStatus";
import { MetricExplanation } from "../components/MetricTable";
import { PreviewResults, rolesFor, type ResultTab } from "../components/PreviewResults";
import { SummaryTable } from "../components/SummaryTable";
import { Button, Checkbox, Details, DownloadLink, Empty, ErrorNotice, Facts, Loading, Notice, PageHeader, Panel, Select, Tabs, Tag } from "../components/ui";
import { useRange } from "../hooks/useRange";
import { useRequest } from "../hooks/useRequest";
import { useWorkspace } from "../hooks/useWorkspace";
import { api } from "../services/api";
import type { Experiment, PairedComparison, Recording, Run, SummaryView } from "../types/api";
import { dateTime, milliseconds, number, PROCESSING_CLASS, pValue, seconds, unitLabel } from "../utils/format";

type View = "summary" | "signals" | "runs" | "configuration";
const PAGE = 100;
const SHOWN_METHODS = 5;

/** Unit shared by all signals of the experiment, or a neutral word if they differ. */
function signalUnit(experiment: Experiment, recordings: Recording[]): string {
  const units = new Set(experiment.config.recordings.map((item) => recordings.find((recording) => recording.id === item.recording_id)?.channels[item.channel]?.unit ?? "unknown"));
  const [unit] = units;
  return units.size === 1 && unit && unit !== "unknown" ? unit : "signal unit";
}

function Comparisons({ summary, unit }: { summary: SummaryView; unit: string }) {
  const rows = summary.conditions.flatMap((condition) => condition.comparisons.map((item): [string, PairedComparison] => [condition.noise_label, item]));
  if (rows.length === 0) return null;
  // Notes concern single comparisons; name them unless a note holds for all.
  const notes = [...new Set(rows.flatMap(([, item]) => item.notes))].map((note) => {
    const affected = rows.filter(([, item]) => item.notes.includes(note));
    return { note, where: affected.length === rows.length ? null : affected.map(([condition, item]) => `${item.method} (${condition})`).join(", ") };
  });
  const metricUnit = unitLabel(summary.metric.unit, unit);
  const cell = "num px-3 py-1.5 text-right whitespace-nowrap";
  return (
    <Panel title={`Paired comparison with ${summary.baseline}`} flush>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="border-b border-line text-left text-xs text-ink-2">
              <th scope="col" className="py-2 pr-3 pl-4 font-medium">Condition</th>
              <th scope="col" className="px-3 py-2 font-medium">Method</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Pairs</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Mean difference{metricUnit && ` (${metricUnit})`}</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">{Math.round(summary.confidence * 100)}% CI</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Effect size d<sub>z</sub></th>
              <th scope="col" className="px-3 py-2 text-right font-medium">Shapiro p</th>
              <th scope="col" className="px-3 py-2 text-right font-medium">t-test p (Holm)</th>
              <th scope="col" className="py-2 pr-4 pl-3 text-right font-medium">Wilcoxon p (Holm)</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([condition, item]) => (
              <tr key={`${condition}/${item.method}`} className="border-b border-line/60">
                <td className="py-1.5 pr-3 pl-4">{condition}</td>
                <td className="px-3 py-1.5">{item.method}</td>
                <td className={cell}>{item.n}</td>
                <td className={cell}>{number(item.mean_difference)}</td>
                <td className={cell}>{item.ci_low === null ? "–" : `${number(item.ci_low)} to ${number(item.ci_high)}`}</td>
                <td className={cell}>{number(item.effect_size_dz, 3)}</td>
                <td className={cell}>{pValue(item.shapiro_p)}</td>
                <td className={cell}>{pValue(item.t_test_p_holm)}</td>
                <td className={`${cell} pr-4`}>{pValue(item.wilcoxon_p_holm)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="space-y-2 p-4 text-[13px] text-ink-2">
        <p>Differences are method minus {summary.baseline}, paired by {rows[0]![1].unit}. Holm correction covers the methods within one condition. If the Shapiro p-value is small, prefer the Wilcoxon test.</p>
        {notes.length > 0 && (
          <Notice kind="warning">
            <ul className="space-y-1">
              {notes.map(({ note, where }) => (
                <li key={note}>
                  {note}
                  {where && <span className="block text-xs text-ink-2">Applies to {where}.</span>}
                </li>
              ))}
            </ul>
          </Notice>
        )}
      </div>
    </Panel>
  );
}

function Summary({ experiment }: { experiment: Experiment }) {
  const { catalogue, recordings } = useWorkspace();
  const labels = useMemo(() => experiment.config.methods.map((item) => item.label), [experiment.config]);
  const [metric, setMetric] = useState("snr_db");
  const [baseline, setBaseline] = useState(labels.length > 1 ? labels[0]! : "");
  const summary = useRequest(JSON.stringify([experiment.id, experiment.status, metric, baseline]), () => api.summary(experiment.id, metric, baseline || null));
  const unit = signalUnit(experiment, recordings);
  const info = catalogue?.metrics.find((item) => item.id === metric);
  const hasValues = summary.data?.conditions.some((condition) => condition.methods.some((item) => item.summary));
  return (
    <div className="space-y-4">
      <Panel>
        <div className="grid max-w-2xl gap-4 sm:grid-cols-2">
          <Select label="Metric" value={metric} options={(catalogue?.metrics ?? []).map((item) => ({ value: item.id, label: item.name }))} onChange={setMetric} />
          <Select label="Compare with" value={baseline} options={[{ value: "", label: "No comparison" }, ...labels.map((label) => ({ value: label, label }))]} onChange={setBaseline} />
        </div>
        {info && (
          <div className="mt-3">
            <Details summary={`Definition of ${info.name}`}>
              <MetricExplanation metric={info} />
            </Details>
          </div>
        )}
      </Panel>
      <ErrorNotice error={summary.error} />
      {!summary.data && summary.loading && <Loading>Computing statistics</Loading>}
      {summary.data && (
        <>
          <Panel title="Mean with confidence interval">
            {hasValues ? <SummaryChart summary={summary.data} methods={labels} signalUnit={unit} loading={summary.loading} /> : <Empty title="No values for this metric">It may need a clean reference or beat annotations that these recordings do not have. The run table lists the reasons.</Empty>}
          </Panel>
          <Panel title="Exact values" flush>
            <SummaryTable summary={summary.data} methods={labels} signalUnit={unit} />
          </Panel>
          <Comparisons summary={summary.data} unit={unit} />
        </>
      )}
    </div>
  );
}

function Signals({ experiment, runs }: { experiment: Experiment; runs: Run[] }) {
  const { recordings } = useWorkspace();
  const labels = useMemo(() => experiment.config.methods.map((item) => item.label), [experiment.config]);
  const roles = useMemo(() => rolesFor(labels), [labels]);
  const describe = (run: Run) => {
    const recording = recordings.find((item) => item.id === run.recording_id);
    const { channel, start_s, end_s } = run.selection;
    return `${recording?.name ?? run.recording_id}, ${recording?.channels[channel]?.name ?? `channel ${channel}`}, ${seconds(start_s)} to ${end_s === null ? "end" : seconds(end_s)}`;
  };
  const signals = [...new Map(runs.map((run) => [describe(run), run])).keys()];
  const [signal, setSignal] = useState(signals[0] ?? "");
  const ofSignal = runs.filter((run) => describe(run) === signal);
  const conditions = [...new Set(ofSignal.map((run) => run.noise_label))];
  const [wanted, setCondition] = useState(conditions[0] ?? "");
  const condition = conditions.includes(wanted) ? wanted : (conditions[0] ?? "");
  const ofCondition = ofSignal.filter((run) => run.noise_label === condition);
  const seeds = [...new Set(ofCondition.map((run) => run.seed))];
  const [wantedSeed, setSeed] = useState(seeds[0] ?? 0);
  const seed = seeds.includes(wantedSeed) ? wantedSeed : (seeds[0] ?? 0);
  const group = ofCondition.filter((run) => run.seed === seed);
  const [methods, setMethods] = useState<string[]>(labels.slice(0, SHOWN_METHODS));
  const first = group[0];

  const [range, setRange] = useRange(`${signal}`);
  const [tab, setTab] = useState<ResultTab>("waveforms");
  const [format, setFormat] = useState<"pdf" | "svg" | "png">("pdf");
  const view = { start_s: range?.[0] ?? null, end_s: range?.[1] ?? null, spectrograms: tab === "spectrograms" };
  const comparison = useRequest(first && methods.length > 0 ? JSON.stringify([experiment.id, first.index, methods, view]) : null, (abort) => api.comparison(experiment.id, first!.index, methods, view, abort), 150);

  return (
    <div className="space-y-4">
      <Panel>
        <div className="space-y-4">
          <div className="grid gap-4 md:grid-cols-3">
            <Select label="Signal" value={signal} options={signals.map((value) => ({ value, label: value }))} onChange={setSignal} />
            <Select label="Noise condition" value={condition} options={conditions.map((value) => ({ value, label: value }))} onChange={setCondition} />
            <Select label="Seed" value={String(seed)} options={seeds.map((value) => ({ value: String(value), label: String(value) }))} onChange={(value) => setSeed(Number(value))} />
          </div>
          <fieldset>
            <legend className="mb-1.5 text-xs text-ink-2">Methods shown, at most {SHOWN_METHODS}</legend>
            <div className="flex flex-wrap gap-x-5 gap-y-1.5">
              {labels.map((label) => (
                <Checkbox
                  key={label}
                  label={label}
                  checked={methods.includes(label)}
                  onChange={(checked) => setMethods(checked ? labels.filter((item) => item === label || methods.includes(item)).slice(0, SHOWN_METHODS) : methods.filter((item) => item !== label))}
                />
              ))}
            </div>
          </fieldset>
        </div>
      </Panel>
      <ErrorNotice error={comparison.error} />
      {methods.length === 0 && <Notice>Choose at least one method.</Notice>}
      {comparison.data ? (
        <PreviewResults preview={comparison.data} loading={comparison.loading} range={range} onRange={setRange} tab={tab} onTab={setTab} roles={roles} />
      ) : (
        comparison.loading && <Loading>Recomputing signals from the stored configuration</Loading>
      )}
      <Panel title="Export this condition" aside={<Tabs label="Figure format" value={format} options={[{ value: "pdf", label: "PDF" }, { value: "svg", label: "SVG" }, { value: "png", label: "PNG" }]} onChange={setFormat} />}>
        <ul className="space-y-2">
          {group.map((run) => (
            <li key={run.index} className="flex flex-wrap items-center gap-2 text-[13px]">
              <span className="min-w-52 flex-1">{run.method}</span>
              {run.status === "completed" ? (
                <>
                  <DownloadLink href={api.figureUrl(experiment.id, run.index, format, { start_s: range?.[0], end_s: range?.[1] })}>Figure, {range ? "visible interval" : "whole segment"}</DownloadLink>
                  <DownloadLink href={api.signalsUrl(experiment.id, run.index)}>Signals as NPZ</DownloadLink>
                </>
              ) : (
                <span className="text-bad">Failed: {run.error?.message}</span>
              )}
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-ink-3">Figures are drawn from all samples. An interval must last at least one second.</p>
      </Panel>
    </div>
  );
}

function Runs({ experiment, runs }: { experiment: Experiment; runs: Run[] }) {
  const { catalogue, recordings } = useWorkspace();
  const [page, setPage] = useState(0);
  const [onlyFailed, setOnlyFailed] = useState(false);
  const metrics = (catalogue?.metrics ?? []).filter((metric) => runs.some((run) => typeof run.output_metrics[metric.id] === "number"));
  const unit = signalUnit(experiment, recordings);
  const filtered = onlyFailed ? runs.filter((run) => run.status === "failed") : runs;
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE));
  const current = Math.min(page, pages - 1);
  const reasons = [...new Set(runs.flatMap((run) => Object.entries(run.unavailable).map(([id, reason]) => `${catalogue?.metrics.find((metric) => metric.id === id)?.name ?? id}: ${reason}`)))];
  return (
    <div className="space-y-4">
      <Panel
        title={`${filtered.length.toLocaleString()} ${filtered.length === 1 ? "run" : "runs"}`}
        flush
        aside={
          <>
            {experiment.failed_runs > 0 && <Checkbox label="Only failed runs" checked={onlyFailed} onChange={(value) => (setOnlyFailed(value), setPage(0))} />}
            {pages > 1 && (
              <span className="flex items-center gap-1">
                <Button variant="quiet" disabled={current === 0} onClick={() => setPage(current - 1)}>Previous</Button>
                {current + 1} of {pages}
                <Button variant="quiet" disabled={current === pages - 1} onClick={() => setPage(current + 1)}>Next</Button>
              </span>
            )}
          </>
        }
      >
        <div className="max-h-[70vh] overflow-auto">
          <table className="text-xs">
            <thead className="sticky top-0 bg-panel">
              <tr className="border-b border-line text-left align-bottom text-ink-2">
                {["Run", "Recording", "Condition", "Seed", "Method", "Processing", "Duration"].map((name, index) => (
                  <th key={name} scope="col" className={`py-2 font-medium ${index === 0 ? "pr-3 pl-4" : "px-3"}`}>{name}</th>
                ))}
                {metrics.map((metric) => (
                  <th key={metric.id} scope="col" className="min-w-24 px-3 py-2 text-right font-medium">
                    {metric.name}
                    {unitLabel(metric.unit, unit) && <span className="block font-normal text-ink-3">{unitLabel(metric.unit, unit)}</span>}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filtered.slice(current * PAGE, (current + 1) * PAGE).map((run) => (
                <tr key={run.index} className="border-b border-line/60">
                  <td className="num py-1 pr-3 pl-4">{run.index}</td>
                  <td className="px-3 py-1 whitespace-nowrap">{recordings.find((item) => item.id === run.recording_id)?.name ?? run.recording_id}</td>
                  <td className="px-3 py-1 whitespace-nowrap">{run.noise_label}</td>
                  <td className="num px-3 py-1">{run.seed}</td>
                  <td className="px-3 py-1 whitespace-nowrap">
                    {run.method} {run.uses_privileged_reference && <Tag tone="warning" title="Uses a reference derived from the injected noise">Privileged</Tag>}
                  </td>
                  {run.status === "failed" ? (
                    <td colSpan={metrics.length + 2} className="px-3 py-1 text-bad">Failed: {run.error?.message}</td>
                  ) : (
                    <>
                      <td className="px-3 py-1 whitespace-nowrap">{run.processing_class && PROCESSING_CLASS[run.processing_class]?.short}</td>
                      <td className="num px-3 py-1 text-right whitespace-nowrap">{milliseconds(run.elapsed_s)}</td>
                      {metrics.map((metric) => {
                        const value = run.output_metrics[metric.id];
                        return (
                          <td key={metric.id} title={typeof value === "number" ? String(value) : run.unavailable[metric.id]} className="num px-3 py-1 text-right">
                            {typeof value === "number" ? number(value) : "n/a"}
                          </td>
                        );
                      })}
                    </>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      {reasons.length > 0 && (
        <Panel title="Values that could not be computed">
          <ul className="list-disc space-y-1 pl-4 text-[13px] text-ink-2">
            {reasons.map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </Panel>
      )}
    </div>
  );
}

function Configuration({ experiment }: { experiment: Experiment }) {
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_380px]">
      <Panel title="Configuration">
        <pre className="num overflow-x-auto text-xs leading-relaxed">{JSON.stringify(experiment.config, null, 2)}</pre>
      </Panel>
      <Panel title="Provenance">
        <Facts
          items={[
            ["Identifier", <span className="num">{experiment.id}</span>],
            ["Submitted", dateTime(experiment.created_at)],
            ["Finished", experiment.finished_at ? dateTime(experiment.finished_at) : "–"],
            ["Configuration digest", <span className="num text-xs">{experiment.config_digest}</span>],
            ...Object.entries(experiment.environment).map(([name, value]): [string, React.ReactNode] => [name.replaceAll("_", " "), <span className="num text-xs">{value}</span>]),
          ]}
        />
      </Panel>
    </div>
  );
}

function ExperimentResults({ experiment }: { experiment: Experiment }) {
  const { recordings } = useWorkspace();
  const [view, setView] = useState<View>("summary");
  const active = isActive(experiment);
  const runs = useRequest(active ? null : `${experiment.id}-${experiment.status}`, () => api.runs(experiment.id));
  const synthetic = experiment.config.recordings.filter((item) => recordings.find((recording) => recording.id === item.recording_id)?.origin === "synthetic").length;
  return (
    <div className="space-y-4">
      <Panel>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px]">
          <ExperimentStatus experiment={experiment} />
          <span className="num text-ink-2">{experiment.id}</span>
          <span className="text-ink-2">{dateTime(experiment.created_at)}</span>
          <span className="text-ink-2">
            {experiment.finished_runs} of {experiment.total_runs} runs{experiment.failed_runs > 0 && `, ${experiment.failed_runs} failed`}
          </span>
          <span className="ml-auto flex flex-wrap gap-2">
            <DownloadLink href={api.exportUrl(experiment.id, "csv")}>CSV</DownloadLink>
            <DownloadLink href={api.exportUrl(experiment.id, "json")}>JSON</DownloadLink>
          </span>
        </div>
        {experiment.description && <p className="mt-2 max-w-[80ch] text-ink-2">{experiment.description}</p>}
        {experiment.error && <p className="mt-2 text-bad">{experiment.error}</p>}
      </Panel>
      {synthetic > 0 && (
        <Notice kind="warning">
          {synthetic === experiment.config.recordings.length ? "All signals in this experiment are synthetic." : `${synthetic} of ${experiment.config.recordings.length} signals are synthetic.`} The results describe the behaviour of the methods on a mathematical model, not on recorded ECGs.
        </Notice>
      )}
      {active ? (
        <Loading>Results appear when the experiment has finished</Loading>
      ) : (
        <>
          <Tabs
            label="Result view"
            value={view}
            options={[
              { value: "summary", label: "Summary" },
              { value: "signals", label: "Signals" },
              { value: "runs", label: "All runs" },
              { value: "configuration", label: "Configuration" },
            ]}
            onChange={setView}
          />
          <ErrorNotice error={runs.error} />
          {view === "configuration" ? (
            <Configuration experiment={experiment} />
          ) : !runs.data ? (
            runs.loading && <Loading>Reading results</Loading>
          ) : runs.data.length === 0 ? (
            <Panel>
              <Empty title="This experiment has no runs">It ended before the first run finished.</Empty>
            </Panel>
          ) : view === "summary" ? (
            <Summary experiment={experiment} />
          ) : view === "signals" ? (
            <Signals experiment={experiment} runs={runs.data} />
          ) : (
            <Runs experiment={experiment} runs={runs.data} />
          )}
        </>
      )}
    </div>
  );
}

export function Results() {
  const { experiments } = useWorkspace();
  const { id } = useParams();
  const navigate = useNavigate();
  const experiment = id ? experiments.find((item) => item.id === id) : (experiments.find((item) => !isActive(item)) ?? experiments[0]);
  return (
    <>
      <PageHeader title="Results and Comparisons" lead="Compare methods on identical signals. Tables show the values behind every chart, and each result links to the configuration that produced it." />
      {experiments.length === 0 ? (
        <Panel>
          <Empty title="No experiments yet" action={<Link to="/experiments" className="text-accent hover:underline">Design an experiment</Link>}>
            Results appear here after an experiment has run.
          </Empty>
        </Panel>
      ) : (
        <div className="space-y-4">
          <div className="max-w-xl">
            <Select
              label="Experiment"
              value={experiment?.id ?? ""}
              options={[...(experiment ? [] : [{ value: "", label: "Choose an experiment" }]), ...experiments.map((item) => ({ value: item.id, label: `${item.name}, ${dateTime(item.created_at)}${item.parent_id ? ", repetition" : ""}` }))]}
              onChange={(value) => void navigate(`/results/${value}`)}
            />
          </div>
          {experiment ? <ExperimentResults key={experiment.id} experiment={experiment} /> : <Notice kind="error">The experiment {id} does not exist in this project.</Notice>}
        </div>
      )}
    </>
  );
}
