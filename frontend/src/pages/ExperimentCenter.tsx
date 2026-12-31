import { Play, Plus, RotateCcw, Save, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { methodRole } from "../charts/theme";
import { DesignLibrary } from "../components/DesignLibrary";
import { DesignReview } from "../components/DesignReview";
import { EvaluationEditor } from "../components/EvaluationEditor";
import { ExperimentStatus, isActive } from "../components/ExperimentStatus";
import { MethodList } from "../components/MethodEditor";
import { MetricChoice } from "../components/MetricChoice";
import { NoRecording } from "../components/NoRecording";
import { describeNoise } from "../components/NoiseSummary";
import { DECIMAL, NumberField } from "../components/NumberField";
import { Button, Checkbox, Details, Empty, ErrorNotice, Field, IconButton, Loading, Notice, PageHeader, Panel, Select, TextField } from "../components/ui";
import { useKeys } from "../hooks/useKeys";
import { useAction, useRequest } from "../hooks/useRequest";
import { useStoredState } from "../hooks/useStoredState";
import { initialSelection, useWorkspace } from "../hooks/useWorkspace";
import { api } from "../services/api";
import type { Experiment, ExperimentConfig, NoiseConfig, Selection } from "../types/api";
import { clone, uniqueLabel, validLabels } from "../utils/defaults";
import { dateTime, number, seconds } from "../utils/format";

interface Draft {
  name: string;
  description: string;
  recordings: Selection[];
  conditions: NoiseConfig[];
  includeClean: boolean;
  /** Seeds as text, such as "1-5, 9". */
  seeds: string;
  /** `null` computes every metric. */
  metrics: string[] | null;
  primaryMetric: string | null;
  storeSignals: boolean;
  /** Saved design that the form was loaded from. */
  designId: string | null;
}
const EMPTY: Draft = { name: "", description: "", recordings: [], conditions: [], includeClean: false, seeds: "1-5", metrics: null, primaryMetric: null, storeSignals: true, designId: null };
const isDraft = (value: unknown): value is Draft =>
  typeof value === "object" && value !== null && Array.isArray((value as Draft).recordings) && Array.isArray((value as Draft).conditions) && typeof (value as Draft).seeds === "string";
const NAME_MISSING = "Give the experiment a name.";
const MAX_RUNS = 5000;
const MAX_SEEDS = 500;

/** Read "24, 12, 0 -6" as numbers, or return `null` if any part is not one. */
export function parseLevels(text: string): number[] | null {
  const parts = text.split(/[\s,;]+/).filter(Boolean);
  const values = parts.map((part) => (DECIMAL.test(part) ? Number(part) : Number.NaN));
  return parts.length > 0 && values.every((value) => Number.isFinite(value) && value >= -60 && value <= 120) ? [...new Set(values)] : null;
}

/** Read "1-5, 9" as a list of distinct seeds, or return `null` if it is not one. */
export function parseSeeds(text: string): number[] | null {
  const seeds = new Set<number>();
  for (const part of text.split(/[\s,;]+/).filter(Boolean)) {
    const match = /^(\d+)(?:-(\d+))?$/.exec(part);
    if (!match) return null;
    const first = Number(match[1]);
    const last = Number(match[2] ?? match[1]);
    if (last < first || last >= 2 ** 32 || last - first >= MAX_SEEDS) return null;
    for (let seed = first; seed <= last; seed += 1) seeds.add(seed);
  }
  return seeds.size > 0 && seeds.size <= MAX_SEEDS ? [...seeds] : null;
}

/** Write seeds in the notation that `parseSeeds` reads. */
export function formatSeeds(seeds: number[]): string {
  const parts: string[] = [];
  let index = 0;
  while (index < seeds.length) {
    let end = index;
    while (seeds[end + 1] === seeds[end]! + 1) end += 1;
    parts.push(end === index ? String(seeds[index]) : `${seeds[index]}-${seeds[end]}`);
    index = end + 1;
  }
  return parts.join(", ");
}

/** Runs of a full factorial design. Without noise, seeds change nothing, so they are not repeated. */
export function countRuns(draft: Pick<Draft, "recordings" | "conditions" | "includeClean">, seeds: number, methods: number): number {
  const clean = draft.includeClean || draft.conditions.length === 0 ? 1 : 0;
  return draft.recordings.length * (draft.conditions.length * seeds + clean) * methods;
}

const sameSegment = (a: Selection, b: Selection) => a.recording_id === b.recording_id && a.channel === b.channel && a.start_s === b.start_s && a.end_s === b.end_s;

function RecordingRows({ draft, change }: { draft: Draft; change: (part: Partial<Draft>) => void }) {
  const { recordings, selection, recording } = useWorkspace();
  const update = (index: number, part: Partial<Selection>) => change({ recordings: draft.recordings.map((item, i) => (i === index ? { ...item, ...part } : item)) });
  const rows = useKeys(draft.recordings.length);
  const unused = recordings.filter((item) => !draft.recordings.some((used) => used.recording_id === item.id));
  return (
    <div className="space-y-2">
      {draft.recordings.map((item, index) => {
        const info = recordings.find((candidate) => candidate.id === item.recording_id);
        return (
          <div key={rows.keys[index]} className="rounded border border-line bg-raised p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="min-w-0 truncate text-[13px] font-medium">{info?.name ?? "Recording no longer available"}</span>
              <IconButton label={`Remove ${info?.name ?? "recording"} from the design`} onClick={() => (rows.remove(index), change({ recordings: draft.recordings.filter((_, i) => i !== index) }))}>
                <Trash2 size={14} aria-hidden />
              </IconButton>
            </div>
            {info && (
              <div className="mt-1 grid grid-cols-3 gap-3">
                <Select label="Channel" value={String(item.channel)} options={info.channels.map((channel) => ({ value: String(channel.index), label: channel.name }))} onChange={(channel) => update(index, { channel: Number(channel) })} />
                <NumberField label="Start" unit="s" value={item.start_s} minimum={0} maximum={item.end_s ?? info.duration_s} exclusiveMaximum onChange={(start_s) => start_s !== null && update(index, { start_s })} />
                <NumberField label="End" unit="s" value={item.end_s ?? info.duration_s} minimum={item.start_s} exclusiveMinimum maximum={info.duration_s} onChange={(end_s) => end_s !== null && update(index, { end_s })} />
                {item.paired_reference_id && (
                  <p className="col-span-3 text-xs text-ink-2">
                    Compared with the paired clean recording {recordings.find((other) => other.id === item.paired_reference_id)?.name ?? "that is no longer available"}.
                  </p>
                )}
                <div className="col-span-3">
                  <TextField
                    label="Independent source (optional)"
                    value={item.source ?? ""}
                    placeholder="Recognised automatically"
                    onChange={(source) => update(index, { source: source.trim() === "" ? null : source.slice(0, 120) })}
                    help={index === 0 ? "Person or original recording. Recordings with the same name count as one in the statistics. Do not enter real names." : undefined}
                  />
                </div>
              </div>
            )}
          </div>
        );
      })}
      <div className="flex flex-wrap items-end gap-3">
        {selection && recording && (
          <Button disabled={draft.recordings.some((item) => sameSegment(item, selection))} onClick={() => change({ recordings: [...draft.recordings, clone(selection)] })}>
            <Plus size={14} aria-hidden />
            Add active segment
          </Button>
        )}
        {unused.length > 0 && (
          <div className="min-w-52 flex-1">
            <Select
              label="Add another recording"
              value=""
              options={[{ value: "", label: "Choose a recording" }, ...unused.map((item) => ({ value: item.id, label: `${item.name}, ${seconds(item.duration_s)}` }))]}
              onChange={(id) => {
                const found = recordings.find((item) => item.id === id);
                if (found) change({ recordings: [...draft.recordings, initialSelection(found)] });
              }}
            />
          </div>
        )}
      </div>
    </div>
  );
}

function ConditionRows({ draft, change }: { draft: Draft; change: (part: Partial<Draft>) => void }) {
  const { noise, catalogue } = useWorkspace();
  const [levels, setLevels] = useState("24, 18, 12, 6, 0, -6");
  const parsed = parseLevels(levels);
  const names = Object.fromEntries((catalogue?.noise_models ?? []).map((item) => [item.id, item.name]));
  const add = (items: NoiseConfig[]) => {
    const labels = draft.conditions.map((item) => item.label);
    const next = items.map((item) => {
      const label = uniqueLabel(item.label.trim() || "Noise", labels);
      labels.push(label);
      return { ...clone(item), label };
    });
    change({ conditions: [...draft.conditions, ...next] });
  };
  return (
    <div className="space-y-3">
      {draft.conditions.length > 0 && (
        <ul className="divide-y divide-line rounded border border-line">
          {draft.conditions.map((item, index) => (
            <li key={index} className="flex items-center gap-2 py-1 pr-1 pl-3 text-[13px]">
              <div className="min-w-0 flex-1">
                <p className="font-medium">{item.label}</p>
                <p className="text-xs text-ink-2">{describeNoise(item, names)}</p>
              </div>
              <IconButton label={`Remove condition ${item.label}`} onClick={() => change({ conditions: draft.conditions.filter((_, i) => i !== index) })}>
                <Trash2 size={14} aria-hidden />
              </IconButton>
            </li>
          ))}
        </ul>
      )}
      <p className="text-[13px] text-ink-2">
        Noise Laboratory: {describeNoise(noise, names)}.{" "}
        <Link to="/noise" className="text-accent hover:underline">
          Change
        </Link>
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Button onClick={() => add([noise])}>
          <Plus size={14} aria-hidden />
          Add this condition
        </Button>
        <div className="min-w-44 flex-1">
          <Field label="SNR levels" unit="dB" error={parsed ? null : "Enter numbers between -60 and 120, separated by commas."}>
            {(ids) => <input {...ids} className="field num" value={levels} onChange={(event) => setLevels(event.target.value)} />}
          </Field>
        </div>
        <Button disabled={!parsed} onClick={() => parsed && add(parsed.map((level) => ({ ...noise, level_mode: "snr", target_snr_db: level, label: `${noise.label.trim() || "Noise"}, ${level} dB` })))}>
          Add one per level
        </Button>
      </div>
      {draft.conditions.length > 0 ? (
        <Checkbox
          label="Also run without added noise"
          checked={draft.includeClean}
          onChange={(includeClean) => change({ includeClean })}
          help="Shows how much a method changes a signal that needs no cleaning."
        />
      ) : (
        <p className="text-[13px] text-ink-2">Without a noise condition, the methods run on the recordings as they are.</p>
      )}
    </div>
  );
}

function Verification({ experiment }: { experiment: Experiment }) {
  const result = useRequest(experiment.id, () => api.verification(experiment.id));
  if (!result.data) return result.error ? <ErrorNotice error={result.error} /> : <Loading>Comparing runs</Loading>;
  const { data } = result;
  const same = data.complete && data.identical_runs === data.expected_runs;
  const missing = data.expected_runs - data.compared_runs;
  const original = (
    <Link to={`/results/${data.original_id}`} className="text-accent hover:underline">
      the original experiment
    </Link>
  );
  const changes = Object.entries(data.environment_changes);
  return (
    <div className="mt-2">
      <Notice kind={same ? "info" : "warning"}>
        <p>
          {data.compared_runs === 0 ? (
            <>Nothing can be compared, because {original} or this one stopped before its first run.</>
          ) : (
            <>
              {data.identical_runs} of {data.compared_runs} runs are bit-identical to {original}.
              {missing > 0 && ` ${missing} of ${data.expected_runs} runs exist in one of the two only.`}
            </>
          )}
          {data.mismatched_runs.length > 0 && ` Largest relative difference of a metric: ${number(data.largest_relative_metric_difference, 3)}.`}
        </p>
        {changes.length > 0 && (
          <p className="mt-1 text-xs text-ink-2">Software changed since: {changes.map(([name, [before, after]]) => `${name} ${before?.slice(0, 12) ?? "none"} to ${after?.slice(0, 12) ?? "none"}`).join(", ")}</p>
        )}
      </Notice>
    </div>
  );
}

function ExperimentRow({ experiment, onReuse }: { experiment: Experiment; onReuse: (config: ExperimentConfig) => void }) {
  const { refreshExperiments } = useWorkspace();
  const { busy, error, run } = useAction();
  const active = isActive(experiment);
  const share = experiment.total_runs > 0 ? experiment.finished_runs / experiment.total_runs : 0;
  return (
    <li className="px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Link to={`/results/${experiment.id}`} className="font-medium hover:text-accent">
          {experiment.name}
        </Link>
        <ExperimentStatus experiment={experiment} />
        {experiment.parent_id && <span className="text-xs text-ink-3">Repetition</span>}
      </div>
      <p className="mt-0.5 text-xs text-ink-3">
        <span className="num">{experiment.id}</span>, {dateTime(experiment.created_at)},{" "}
        <span className="num">
          {experiment.finished_runs}/{experiment.total_runs}
        </span>{" "}
        runs{experiment.failed_runs > 0 && `, ${experiment.failed_runs} failed`}
      </p>
      {active && (
        <div role="progressbar" aria-label={`Progress of ${experiment.name}`} aria-valuemin={0} aria-valuemax={experiment.total_runs} aria-valuenow={experiment.finished_runs} className="mt-2 h-1 overflow-hidden rounded bg-line">
          <div className="h-full bg-accent transition-[width]" style={{ width: `${share * 100}%` }} />
        </div>
      )}
      {experiment.error && <p className="mt-1 text-[13px] text-bad">{experiment.error}</p>}
      <div className="mt-1.5 -ml-3 flex flex-wrap">
        {active ? (
          <Button variant="quiet" busy={busy} onClick={() => void run(async () => (await api.cancelExperiment(experiment.id), refreshExperiments()))}>
            Cancel
          </Button>
        ) : (
          <>
            <Button variant="quiet" busy={busy} onClick={() => void run(async () => (await api.repeatExperiment(experiment.id), refreshExperiments()))} title="Run the identical configuration again and compare the results bit by bit">
              <RotateCcw size={13} aria-hidden />
              Repeat
            </Button>
            <Button variant="quiet" onClick={() => onReuse(experiment.config)}>
              Use as new design
            </Button>
          </>
        )}
      </div>
      <ErrorNotice error={error} />
      {experiment.parent_id && !active && <Verification experiment={experiment} />}
    </li>
  );
}

export function ExperimentCenter() {
  const { catalogue, recordings, methods, setMethods, evaluation, setEvaluation, experiments, refreshExperiments } = useWorkspace();
  const [stored, setDraft] = useStoredState<Draft>("draft", EMPTY, isDraft);
  const { busy, error, run } = useAction();
  // Messages about the form, with the design they refer to. They end with the next change.
  const [submitted, setSubmitted] = useState<{ experiment: Experiment; design: string } | null>(null);
  // Drafts stored by earlier versions lack the newer fields.
  const draft = { ...EMPTY, ...stored };
  const designs = useRequest("designs", api.designs);
  const saving = useAction();
  const [saved, setSaved] = useState<{ name: string; design: string } | null>(null);
  // Counts how often a design was loaded. Fields then start anew, without invalid text.
  const [loaded, setLoaded] = useState(0);
  const [opened, setOpened] = useState<string | null>(null);
  const seeds = parseSeeds(draft.seeds);
  const metrics = catalogue?.metrics ?? [];
  const change = (part: Partial<Draft>) => {
    setDraft((previous) => ({ ...EMPTY, ...previous, ...part }));
  };

  const runs = countRuns(draft, seeds?.length ?? 0, methods.length);
  const problems = [
    draft.name.trim() === "" && NAME_MISSING,
    draft.recordings.length === 0 && "Add at least one recording.",
    draft.recordings.some((item) => ![item.recording_id, item.paired_reference_id ?? item.recording_id].every((id) => recordings.some((recording) => recording.id === id))) && "Remove recordings that are no longer available.",
    !seeds && "Correct the list of seeds.",
    !validLabels(methods) && "Every method needs its own label.",
    draft.metrics?.length === 0 && "Choose at least one metric.",
    runs > MAX_RUNS && `The design has ${runs.toLocaleString()} runs. The limit is ${MAX_RUNS.toLocaleString()}.`,
  ].filter((item): item is string => Boolean(item));

  const config: ExperimentConfig = {
    name: draft.name.trim(),
    description: draft.description,
    recordings: draft.recordings,
    noise_conditions: draft.conditions,
    include_clean_condition: draft.includeClean,
    seeds: seeds ?? [],
    methods,
    evaluation: { ...evaluation, metrics: draft.metrics },
    primary_metric: draft.primaryMetric,
    store_signals: draft.storeSignals,
  };
  const current = JSON.stringify(config);
  // A missing name does not keep the rest from being examined.
  const complete = recordings.length > 0 && problems.every((item) => item === NAME_MISSING);
  const examined = { ...config, name: config.name || "Unnamed", description: "" };
  const review = useRequest(complete ? JSON.stringify(examined) : null, (abort) => api.reviewDesign(examined, abort), 400);

  const submit = () =>
    run(async () => {
      setSaved(null);
      setSubmitted({ experiment: await api.submitExperiment(config), design: current });
      await refreshExperiments();
    });
  const origin = designs.data?.find((item) => item.id === draft.designId) ?? null;
  const save = (id: string | null) =>
    saving.run(async () => {
      const design = await api.saveDesign(config, id);
      change({ designId: design.id });
      setSubmitted(null);
      setSaved({ name: design.name, design: current });
      designs.reload();
    });
  const reuse = (config: ExperimentConfig, designId: string | null = null, file: string | null = null) => {
    setLoaded((count) => count + 1);
    setOpened(file);
    change({
      name: config.name,
      description: config.description,
      recordings: config.recordings,
      conditions: config.noise_conditions,
      includeClean: config.include_clean_condition,
      seeds: formatSeeds(config.seeds),
      metrics: config.evaluation.metrics,
      primaryMetric: config.primary_metric ?? null,
      storeSignals: config.store_signals ?? true,
      designId,
    });
    setMethods(config.methods);
    // The choice of metrics belongs to the experiment. The laboratories keep showing all of them.
    setEvaluation({ ...config.evaluation, metrics: null });
    window.scrollTo({ top: 0 });
  };

  return (
    <>
      <PageHeader title="Experiment Center" lead="Run every method on every recording, noise condition and seed. The design, software versions, signals and results are stored permanently and never overwritten." />
      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,440px)]">
        <div key={loaded} className="min-w-0 space-y-4">
          {recordings.length === 0 ? (
            <NoRecording />
          ) : (
            <>
              <Panel title="New experiment">
                <div className="space-y-3">
                  <TextField label="Name" value={draft.name} onChange={(name) => change({ name })} />
                  <Field label="Purpose (optional)">{(ids) => <textarea {...ids} rows={2} className="field" value={draft.description} onChange={(event) => change({ description: event.target.value })} />}</Field>
                </div>
              </Panel>
              <Panel title="Recordings">
                <RecordingRows draft={draft} change={change} />
              </Panel>
              <Panel title="Noise conditions">
                <ConditionRows draft={draft} change={change} />
              </Panel>
              <Panel title="Repetitions">
                <div className="space-y-2">
                  <div className="max-w-xs">
                    <Field label="Random seeds" error={seeds ? null : `Enter whole numbers or ranges, such as 1-5, 9. At most ${MAX_SEEDS} seeds.`}>
                      {(ids) => <input {...ids} className="field num" value={draft.seeds} onChange={(event) => change({ seeds: event.target.value })} />}
                    </Field>
                  </div>
                  <p className="max-w-[70ch] text-xs text-ink-3">Every method sees the same noise for the same seed. More seeds describe the noise better, but only more recordings support conclusions about ECGs in general.</p>
                </div>
              </Panel>
              <Panel title="Methods" aside={<span>Shared with the Filtering Laboratory</span>}>
                <MethodList methods={methods} onChange={setMethods} maximum={30} roles={methods.map((_, index) => methodRole(index))} />
              </Panel>
              <Panel title="Evaluation">
                <div className="space-y-4">
                  <div className="max-w-md">
                    <Select
                      label="Primary metric"
                      value={draft.primaryMetric ?? ""}
                      options={[{ value: "", label: "None" }, ...metrics.filter((item) => draft.metrics?.includes(item.id) ?? true).map((item) => ({ value: item.id, label: item.name }))]}
                      onChange={(id) => change({ primaryMetric: id || null })}
                      help="The one metric that answers your question. Fix it before you see results; with many metrics, some comparison looks favourable by chance."
                    />
                  </div>
                  <Checkbox
                    label="Compute every metric"
                    checked={draft.metrics === null}
                    onChange={(all) => change({ metrics: all ? null : metrics.map((item) => item.id) })}
                    help="Metrics without the reference or annotations that they need stay empty, with the reason."
                  />
                  {draft.metrics !== null && (
                    <MetricChoice
                      metrics={metrics}
                      chosen={draft.metrics}
                      onChange={(chosen) => change({ metrics: chosen, primaryMetric: draft.primaryMetric !== null && chosen.includes(draft.primaryMetric) ? draft.primaryMetric : null })}
                    />
                  )}
                  <Checkbox
                    label="Store the signals of every run"
                    checked={draft.storeSignals}
                    onChange={(storeSignals) => change({ storeSignals })}
                    help="Without them, signals are computed again from the configuration when you open or export them."
                  />
                  <Details summary="Evaluation conventions">
                    <EvaluationEditor />
                  </Details>
                </div>
              </Panel>
              <Panel>
                <div className="space-y-3">
                  <p className="text-[13px]">
                    <span className="num font-medium">{runs.toLocaleString()}</span> runs
                    <span className="text-ink-2">
                      : {draft.recordings.length} {draft.recordings.length === 1 ? "recording" : "recordings"}, {draft.conditions.length} noise {draft.conditions.length === 1 ? "condition" : "conditions"}
                      {(draft.includeClean || draft.conditions.length === 0) && " plus no added noise"}, {seeds?.length ?? 0} {seeds?.length === 1 ? "seed" : "seeds"}, {methods.length} {methods.length === 1 ? "method" : "methods"}
                    </span>
                  </p>
                  {problems.length > 0 && (
                    <ul className="list-disc pl-4 text-[13px] text-ink-2">
                      {problems.map((item) => (
                        <li key={item}>{item}</li>
                      ))}
                    </ul>
                  )}
                  <DesignReview review={review} />
                  <ErrorNotice error={error ?? saving.error} />
                  {saved?.design === current && <Notice>The design {saved.name} was saved.</Notice>}
                  {submitted?.design === current && (
                    <Notice>
                      {submitted.experiment.name} was submitted as <span className="num">{submitted.experiment.id}</span>.{" "}
                      <Link to={`/results/${submitted.experiment.id}`} className="text-accent hover:underline">
                        Open results
                      </Link>
                    </Notice>
                  )}
                  <div className="flex flex-wrap gap-2">
                    <Button variant="primary" busy={busy} disabled={problems.length > 0} onClick={() => void submit()}>
                      <Play size={14} aria-hidden />
                      Run experiment
                    </Button>
                    {origin && (
                      <Button busy={saving.busy} disabled={problems.length > 0} title={`Replace the saved design ${origin.name}`} onClick={() => void save(origin.id)}>
                        <Save size={14} aria-hidden />
                        Save changes
                      </Button>
                    )}
                    <Button busy={saving.busy} disabled={problems.length > 0} onClick={() => void save(null)}>
                      {!origin && <Save size={14} aria-hidden />}
                      {origin ? "Save as new design" : "Save design"}
                    </Button>
                  </div>
                </div>
              </Panel>
            </>
          )}
        </div>
        <div className="min-w-0 space-y-4">
          <DesignLibrary designs={designs} active={draft.designId} opened={opened} onLoad={reuse} />
          <Panel title="Experiments" flush aside={experiments.length > 0 && <span>{experiments.length} stored</span>}>
            {experiments.length === 0 ? (
              <div className="px-4">
                <Empty title="No experiments yet">Finished experiments stay here with everything needed to repeat them.</Empty>
              </div>
            ) : (
              <ul className="divide-y divide-line">
                {experiments.map((experiment) => (
                  <ExperimentRow key={experiment.id} experiment={experiment} onReuse={reuse} />
                ))}
              </ul>
            )}
          </Panel>
        </div>
      </div>
    </>
  );
}
