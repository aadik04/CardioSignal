import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { SummaryChart } from "../charts/SummaryChart";
import { ExperimentStatus, isActive, unusualStatus } from "../components/ExperimentStatus";
import { ComparisonTable } from "../components/ComparisonTable";
import { MetricChoice } from "../components/MetricChoice";
import { MetricExplanation } from "../components/MetricTable";
import { PreviewResults, rolesFor, type ResultTab } from "../components/PreviewResults";
import { ResultFilters } from "../components/ResultFilters";
import { SummaryTable } from "../components/SummaryTable";
import { Button, Checkbox, Details, DownloadLink, Empty, ErrorNotice, Facts, Loading, Notice, PageHeader, Panel, Select, Tabs, Tag } from "../components/ui";
import { useRange } from "../hooks/useRange";
import { useRequest } from "../hooks/useRequest";
import { useWorkspace } from "../hooks/useWorkspace";
import { api } from "../services/api";
import type { AnalysisOptions, Correction, Experiment, ExperimentOverview, PairedComparison, Recording, Run, SummaryKind, SummaryView } from "../types/api";
import { dateTime, milliseconds, number, PROCESSING_CLASS, pValue, seconds, unitLabel } from "../utils/format";
import { applyFilter, BOX_MINIMUM, chartGroups, chartKinds, matches, NO_FILTER, type Match, type ResultFilter } from "../utils/results";

const PAGE = 100;
const SHOWN_METHODS = 5;

/** Shown first in the table of methods and metrics, as far as they were computed. */
const TABLE_METRICS = ["snr_improvement_db", "rmse", "prd_percent", "pearson_r", "log_spectral_distance_db", "r_amplitude_change_percent", "qrs_f1", "processing_time_ms"];

/** Unit shared by all signals of the experiment, or a neutral word if they differ. */
function signalUnit(experiment: Experiment, recordings: Recording[]): string {
  const units = new Set(experiment.config.recordings.map((item) => recordings.find((recording) => recording.id === item.recording_id)?.channels[item.channel]?.unit ?? "unknown"));
  const [unit] = units;
  return units.size === 1 && unit && unit !== "unknown" ? unit : "signal unit";
}

function Comparisons({ summary, href }: { summary: SummaryView; href: string }) {
  const units = new Set(summary.conditions.map((condition) => condition.signal_unit ?? "signal unit"));
  const unit = units.size === 1 ? [...units][0]! : "signal unit";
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
    <Panel title={`Paired comparison with ${summary.baseline}`} flush aside={<DownloadLink variant="quiet" href={href}>CSV</DownloadLink>}>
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
        <p>Differences are method minus {summary.baseline}, paired by {[...new Set(rows.map(([, item]) => item.unit))].join(" or ")}. Only runs with the same input form a pair. The Holm correction covers {summary.correction === "all" ? "all comparisons shown here" : "the methods within one condition"}, but not other metrics. If the Shapiro p-value is small, prefer the Wilcoxon test. With few recordings, neither test can say much.</p>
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

type View = "summary" | "table" | "signals" | "runs" | "configuration";
type FigureFormat = "pdf" | "svg" | "png";
const FORMATS: { value: FigureFormat; label: string }[] = [{ value: "pdf", label: "PDF" }, { value: "svg", label: "SVG" }, { value: "png", label: "PNG" }];

function NothingMatches() {
  return (
    <Panel>
      <Empty title="No runs match the filter">Remove one of the choices above.</Empty>
    </Panel>
  );
}

function Summary({ experiment, overview, match }: { experiment: Experiment; overview: ExperimentOverview; match: Match }) {
  const labels = useMemo(() => experiment.config.methods.map((item) => item.label), [experiment.config]);
  const known = (id: string | null) => overview.metrics.some((item) => item.id === id);
  const [metric, setMetric] = useState(known(overview.primary_metric) ? overview.primary_metric! : known("snr_improvement_db") ? "snr_improvement_db" : (overview.metrics[0]?.id ?? ""));
  const [baseline, setBaseline] = useState(labels.length > 1 ? overview.default_baseline : "");
  const [confidence, setConfidence] = useState("0.95");
  const [correction, setCorrection] = useState<Correction>("condition");
  const [wantedKind, setKind] = useState<SummaryKind>("points");
  const [format, setFormat] = useState<FigureFormat>("pdf");
  const options: AnalysisOptions = { ...match, baseline: baseline || null, confidence: Number(confidence), correction };
  const summary = useRequest(JSON.stringify([experiment.id, metric, options]), (abort) => api.summary(experiment.id, metric, options, abort));
  const info = overview.metrics.find((item) => item.id === metric);
  const data = summary.data;
  const groups = useMemo(() => (data ? chartGroups(data.conditions, data.metric) : []), [data]);
  const kinds = data ? chartKinds(groups, data.metric) : [];
  const kind = kinds.some((item) => item.value === wantedKind) ? wantedKind : "points";
  return (
    <div className="space-y-4">
      <Panel>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Select label="Metric" value={metric} options={overview.metrics.map((item) => ({ value: item.id, label: item.id === overview.primary_metric ? `${item.name} (primary)` : item.name }))} onChange={setMetric} />
          <Select label="Compare with" value={baseline} options={[{ value: "", label: "No comparison" }, ...labels.map((label) => ({ value: label, label }))]} onChange={setBaseline} />
          <Select label="Confidence" value={confidence} options={[{ value: "0.9", label: "90%" }, { value: "0.95", label: "95%" }, { value: "0.99", label: "99%" }]} onChange={setConfidence} />
          <Select label="Holm correction covers" value={correction} options={[{ value: "condition", label: "Methods within one condition" }, { value: "all", label: "All comparisons shown" }]} onChange={setCorrection} disabled={!baseline} />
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
      {!data && summary.loading && <Loading>Computing statistics</Loading>}
      {data && (
        <>
          <Notes items={data.notes} />
          <Panel
            title={kind === "box" ? "Distribution over independent units" : `Mean with ${Math.round(100 * data.confidence)}% confidence interval`}
            aside={<Tabs label="Kind of chart" value={kind} options={kinds} onChange={setKind} />}
          >
            {groups.length === 0 ? (
              <Empty title="No values for this metric">It may need a clean reference or beat annotations that these recordings do not have. The reasons are below the table.</Empty>
            ) : (
              <div className="space-y-5">
                {groups.map((group) => (
                  <section key={`${group.category}/${group.unit}`}>
                    {groups.length > 1 && <h3 className="mb-1 text-[13px] font-medium">{overview.categories[group.category]?.name ?? group.category}{data.metric.unit === "signal" && `, ${group.unit}`}</h3>}
                    <SummaryChart group={group} metric={data.metric} methods={labels} kind={kind} loading={summary.loading} />
                  </section>
                ))}
                <div className="flex flex-wrap items-center gap-3 text-xs text-ink-3">
                  <p className="min-w-60 flex-1">
                    {kind === "box" && `Points are single units. Boxes show median and quartiles, whiskers the range, from ${BOX_MINIMUM} units on. `}
                    {!data.metric.meaningful_zero && "Bars are not offered, because 0 has no special meaning for this metric and their length would mislead."}
                  </p>
                  <Tabs label="Figure format" value={format} options={FORMATS} onChange={setFormat} />
                  <DownloadLink href={api.summaryFigureUrl(experiment.id, metric, kind, format, options)}>Publication figure</DownloadLink>
                </div>
              </div>
            )}
          </Panel>
          <Panel title="Exact values" flush aside={<DownloadLink variant="quiet" href={api.tableUrl(experiment.id, "summary", [metric], options)}>CSV</DownloadLink>}>
            <SummaryTable summary={data} methods={labels} />
          </Panel>
          <Comparisons summary={data} href={api.tableUrl(experiment.id, "comparisons", [metric], options)} />
        </>
      )}
    </div>
  );
}

function Notes({ items }: { items: string[] }) {
  if (items.length === 0) return null;
  return (
    <Notice>
      <ul className="space-y-1">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </Notice>
  );
}

function Table({ experiment, overview, match }: { experiment: Experiment; overview: ExperimentOverview; match: Match }) {
  const labels = useMemo(() => experiment.config.methods.map((item) => item.label), [experiment.config]);
  const [metrics, setMetrics] = useState(() => {
    const wanted = [...new Set([...(overview.primary_metric ? [overview.primary_metric] : []), ...TABLE_METRICS])];
    const known = wanted.filter((id) => overview.metrics.some((item) => item.id === id));
    return known.length > 0 ? known : overview.metrics.slice(0, 1).map((item) => item.id);
  });
  const table = useRequest(metrics.length > 0 ? JSON.stringify([experiment.id, metrics, match]) : null, (abort) => api.table(experiment.id, metrics, match, abort), 150);
  const notes = [...new Set(table.data?.flatMap((item) => item.notes))];
  return (
    <div className="space-y-4">
      <Panel>
        <Details summary={`Metrics shown: ${metrics.length} of ${overview.metrics.length}`}>
          <MetricChoice metrics={overview.metrics} chosen={metrics} onChange={setMetrics} />
        </Details>
      </Panel>
      <ErrorNotice error={table.error} />
      {metrics.length === 0 && <Notice>Choose at least one metric.</Notice>}
      {!table.data && table.loading && <Loading>Computing statistics</Loading>}
      {table.data && (
        <>
          <Notes items={notes} />
          <Panel title="Methods on identical inputs" flush aside={<DownloadLink variant="quiet" href={api.tableUrl(experiment.id, "summary", metrics, match)}>CSV</DownloadLink>}>
            <ComparisonTable analyses={table.data} methods={labels} />
          </Panel>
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
  // Recordings can share a name, so the selection itself tells the signals apart.
  const identity = (run: Run) => JSON.stringify(run.selection);
  const signals = [...new Map(runs.map((run) => [identity(run), describe(run)]))].map(([value, label], index, all) => {
    const place = all.slice(0, index).filter(([, other]) => other === label).length;
    return { value, label: place > 0 ? `${label} (${place + 1})` : label };
  });
  const [signal, setSignal] = useState(signals[0]?.value ?? "");
  const ofSignal = runs.filter((run) => identity(run) === signal);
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
  const [format, setFormat] = useState<FigureFormat>("pdf");
  // The figure needs a second of signal at least.
  const drawn = range && range[1] - range[0] >= 1 ? range : null;
  const view = { start_s: range?.[0] ?? null, end_s: range?.[1] ?? null, spectrograms: tab === "spectrograms" };
  const comparison = useRequest(first && methods.length > 0 ? JSON.stringify([experiment.id, first.index, methods, view]) : null, (abort) => api.comparison(experiment.id, first!.index, methods, view, abort), 150);

  return (
    <div className="space-y-4">
      <Panel>
        <div className="space-y-4">
          <div className="grid gap-4 md:grid-cols-3">
            <Select label="Signal" value={signal} options={signals} onChange={setSignal} />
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
      <Panel title="Export this condition" aside={<Tabs label="Figure format" value={format} options={FORMATS} onChange={setFormat} />}>
        <ul className="space-y-2">
          {group.map((run) => (
            <li key={run.index} className="flex flex-wrap items-center gap-2 text-[13px]">
              <span className="min-w-52 flex-1">{run.method}</span>
              {run.status === "completed" ? (
                <>
                  <DownloadLink href={api.figureUrl(experiment.id, run.index, format, { start_s: drawn?.[0], end_s: drawn?.[1] })}>Figure, {drawn ? "visible interval" : "whole segment"}</DownloadLink>
                  <DownloadLink href={api.signalsUrl(experiment.id, run.index)}>Signals as NPZ</DownloadLink>
                </>
              ) : (
                <span className="text-bad">Failed: {run.error?.message}</span>
              )}
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs text-ink-3">Figures are drawn from all samples.{range && !drawn && " The visible interval is shorter than one second, so they show the whole segment."}</p>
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

/** What the results can show, by the kind of reference behind them. */
function Evidence({ overview }: { overview: ExperimentOverview }) {
  const categories = Object.values(overview.categories);
  return (
    <Notice kind={"synthetic" in overview.categories ? "warning" : "info"}>
      <ul className="space-y-1">
        {categories.map((item) => (
          <li key={item.number}>
            <span className="font-medium">{item.name}.</span> {item.explanation}
          </li>
        ))}
      </ul>
      {categories.length > 1 && <p className="mt-1">These kinds are summarised separately.</p>}
    </Notice>
  );
}

function ExperimentResults({ experiment }: { experiment: Experiment }) {
  const [view, setView] = useState<View>("summary");
  const active = isActive(experiment);
  const runs = useRequest(active ? null : `${experiment.id}-${experiment.status}`, () => api.runs(experiment.id));
  const overview = useRequest(active ? null : `${experiment.id}-${experiment.status}`, () => api.overview(experiment.id));
  const [filter, setFilter] = useState<ResultFilter>(NO_FILTER);
  const match = useMemo(() => (overview.data ? applyFilter(overview.data, filter) : null), [overview.data, filter]);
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
            {!isActive(experiment) && (
              <>
                <DownloadLink href={api.packageUrl(experiment.id, false)} title="Design, all runs, statistics, figures and an explanation of every column">Package</DownloadLink>
                {overview.data?.signals_stored && <DownloadLink href={api.packageUrl(experiment.id, true)} title="The package together with the stored signals of every run">Package with signals</DownloadLink>}
              </>
            )}
            <DownloadLink href={api.experimentDesignUrl(experiment.id)} title="Design file that can be loaded in the Experiment Center, also in another project">Design</DownloadLink>
            <DownloadLink href={api.exportUrl(experiment.id, "csv")} title="One row per run">Runs as CSV</DownloadLink>
            <DownloadLink href={api.exportUrl(experiment.id, "json")} title="Everything that is stored about the experiment">JSON</DownloadLink>
          </span>
        </div>
        {experiment.description && <p className="mt-2 max-w-[80ch] text-ink-2">{experiment.description}</p>}
        {experiment.error && <p className="mt-2 text-bad">{experiment.error}</p>}
      </Panel>
      {overview.data && <Evidence overview={overview.data} />}
      {active ? (
        <Loading>Results appear when the experiment has finished</Loading>
      ) : (
        <>
          <Tabs
            label="Result view"
            value={view}
            options={[
              { value: "summary", label: "Summary" },
              { value: "table", label: "Methods and metrics" },
              { value: "signals", label: "Signals" },
              { value: "runs", label: "All runs" },
              { value: "configuration", label: "Configuration" },
            ]}
            onChange={setView}
          />
          <ErrorNotice error={runs.error ?? overview.error} />
          {view === "configuration" ? (
            <Configuration experiment={experiment} />
          ) : !runs.data || !overview.data ? (
            (runs.loading || overview.loading) && <Loading>Reading results</Loading>
          ) : runs.data.length === 0 ? (
            <Panel>
              <Empty title="This experiment has no runs">It ended before the first run finished.</Empty>
            </Panel>
          ) : view === "signals" ? (
            <Signals experiment={experiment} runs={runs.data} />
          ) : (
            <>
              <ResultFilters overview={overview.data} methods={experiment.config.methods.map((item) => item.label)} filter={filter} onChange={setFilter} />
              {!match ? (
                <NothingMatches />
              ) : view === "summary" ? (
                <Summary experiment={experiment} overview={overview.data} match={match} />
              ) : view === "table" ? (
                <Table experiment={experiment} overview={overview.data} match={match} />
              ) : (
                <Runs experiment={experiment} runs={runs.data.filter((run) => matches(run, overview.data!, match))} />
              )}
            </>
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
              options={[...(experiment ? [] : [{ value: "", label: "Choose an experiment" }]), ...experiments.map((item) => ({ value: item.id, label: [item.name, dateTime(item.created_at), item.parent_id && "repetition", unusualStatus(item)].filter(Boolean).join(", ") }))]}
              onChange={(value) => void navigate(`/results/${value}`)}
            />
          </div>
          {experiment ? <ExperimentResults key={experiment.id} experiment={experiment} /> : <Notice kind="error">The experiment {id} does not exist in this project.</Notice>}
        </div>
      )}
    </>
  );
}
