import { Pencil } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ExperimentStatus } from "../components/ExperimentStatus";
import { AddRecordingButton } from "../components/NoRecording";
import { SummaryTable } from "../components/SummaryTable";
import { Button, Details, Empty, ErrorNotice, Facts, Field, Loading, PageHeader, Panel, Select, TextField } from "../components/ui";
import { useAction, useRequest } from "../hooks/useRequest";
import { useWorkspace } from "../hooks/useWorkspace";
import { api } from "../services/api";
import type { Project } from "../types/api";
import { dateTime, seconds } from "../utils/format";

function TextArea({ label, value, onChange, rows = 3 }: { label: string; value: string; onChange: (value: string) => void; rows?: number }) {
  return <Field label={label}>{(ids) => <textarea {...ids} rows={rows} className="field" value={value} onChange={(event) => onChange(event.target.value)} />}</Field>;
}

function ResearchQuestion({ project }: { project: Project }) {
  const { setProject } = useWorkspace();
  const [draft, setDraft] = useState<Project | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const history = useRequest(showHistory ? `history-${project.revision}` : null, () => api.projectHistory());
  const { busy, error, run } = useAction();

  if (draft) {
    const change = (part: Partial<Project>) => setDraft({ ...draft, ...part });
    return (
      <Panel title="Edit project">
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              const { name, description, research_question, hypothesis, notes } = draft;
              setProject(await api.saveProject({ name, description, research_question, hypothesis, notes }));
              setDraft(null);
            });
          }}
        >
          <TextField label="Project name" value={draft.name} onChange={(name) => change({ name })} />
          <TextArea label="Description" value={draft.description} onChange={(description) => change({ description })} />
          <TextArea label="Research question" value={draft.research_question} onChange={(research_question) => change({ research_question })} />
          <TextArea label="Working hypothesis" value={draft.hypothesis} onChange={(hypothesis) => change({ hypothesis })} />
          <TextArea label="Notes" rows={5} value={draft.notes} onChange={(notes) => change({ notes })} />
          <ErrorNotice error={error} />
          <div className="flex gap-2">
            <Button type="submit" variant="primary" busy={busy} disabled={!draft.name.trim() || !draft.research_question.trim()}>
              Save
            </Button>
            <Button variant="quiet" onClick={() => setDraft(null)}>
              Discard changes
            </Button>
          </div>
        </form>
      </Panel>
    );
  }
  return (
    <Panel
      title="Research question"
      aside={
        <Button variant="quiet" onClick={() => setDraft(project)}>
          <Pencil size={13} aria-hidden />
          Edit
        </Button>
      }
    >
      <div className="space-y-4">
        <p className="max-w-[70ch] text-base leading-relaxed">{project.research_question}</p>
        {project.hypothesis && (
          <div className="max-w-[78ch]">
            <h3 className="mb-0.5 text-xs text-ink-3">Working hypothesis, not an established result</h3>
            <p className="text-ink-2">{project.hypothesis}</p>
          </div>
        )}
        {project.notes && (
          <div className="max-w-[78ch]">
            <h3 className="mb-0.5 text-xs text-ink-3">Notes</h3>
            <p className="whitespace-pre-wrap text-ink-2">{project.notes}</p>
          </div>
        )}
        <div>
          <p className="text-xs text-ink-3">
            Revision {project.revision}, {dateTime(project.created_at)}
            {project.revision > 1 && (
              <button type="button" className="ml-2 text-accent hover:underline" aria-expanded={showHistory} onClick={() => setShowHistory(!showHistory)}>
                {showHistory ? "Hide" : "Show"} earlier wording
              </button>
            )}
          </p>
          {showHistory && (
            <ErrorNotice error={history.error} />
          )}
          {showHistory && !history.data && history.loading && <Loading />}
          {showHistory && history.data && (
            <ol className="mt-2 space-y-2 border-l border-line pl-3 text-[13px]">
              {history.data
                .filter((item) => item.revision !== project.revision)
                .map((item) => (
                  <li key={item.revision}>
                    <p className="text-xs text-ink-3">
                      Revision {item.revision}, {dateTime(item.created_at)}
                    </p>
                    <p>{item.research_question}</p>
                    <p className="text-ink-2">{item.hypothesis}</p>
                  </li>
                ))}
            </ol>
          )}
        </div>
      </div>
    </Panel>
  );
}

function LatestEvaluation() {
  const { experiments, catalogue } = useWorkspace();
  const [wanted, setMetric] = useState<string | null>(null);
  const latest = experiments.find((item) => item.status === "completed" || item.status === "completed_with_failures");
  // An experiment may have computed a part of the metrics only.
  const computed = latest?.config.evaluation.metrics;
  const metrics = (catalogue?.metrics ?? []).filter((item) => computed?.includes(item.id) ?? true);
  const metric = [wanted, latest?.config.primary_metric, "snr_db"].find((id) => metrics.some((item) => item.id === id)) ?? metrics[0]?.id ?? "snr_db";
  const summary = useRequest(latest ? `${latest.id}-${metric}` : null, () => api.summary(latest!.id, metric, {}));
  return (
    <Panel
      title="Latest evaluation"
      flush
      aside={
        latest && (
          <Link to={`/results/${latest.id}`} className="text-accent hover:underline">
            Open {latest.name}
          </Link>
        )
      }
    >
      {!latest ? (
        <div className="px-4">
          <Empty title="No results yet">Evaluation summaries appear here after the first experiment has finished.</Empty>
        </div>
      ) : (
        <>
          <div className="max-w-72 px-4 pt-3 pb-2">
            <Select label="Metric" value={metric} options={metrics.map((item) => ({ value: item.id, label: item.name }))} onChange={setMetric} />
          </div>
          <div className="px-4">
            <ErrorNotice error={summary.error} />
          </div>
          {summary.data ? <SummaryTable summary={summary.data} methods={latest.config.methods.map((item) => item.label)} /> : summary.loading && <div className="px-4"><Loading /></div>}
        </>
      )}
    </Panel>
  );
}

export function Overview() {
  const { project, recording, recordings, catalogue, experiments } = useWorkspace();
  if (!project || !catalogue) return <Loading />;
  const synthetic = recordings.filter((item) => item.origin === "synthetic").length;
  const dataset = recording && (catalogue.datasets.find((item) => item.id === recording.dataset)?.name ?? recording.dataset);
  // Superseded algorithms only serve the repetition of old experiments.
  const algorithms = catalogue.algorithms.filter((item) => item.superseded_by.length === 0);
  const categories = [...new Set(algorithms.map((item) => item.category))];
  return (
    <>
      <PageHeader title={project.name} lead={project.description} actions={<AddRecordingButton variant={recordings.length === 0 ? "primary" : "secondary"} />} />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_360px]">
        <div className="min-w-0 space-y-4">
          <ResearchQuestion project={project} />
          <Panel title="Recent experiments" flush aside={experiments.length > 0 && <Link to="/experiments" className="text-accent hover:underline">All experiments</Link>}>
            {experiments.length === 0 ? (
              <div className="px-4">
                <Empty title="No experiments yet" action={<Link to="/experiments" className="text-accent hover:underline">Design an experiment</Link>}>
                  Try noise and filter settings in the laboratories first. An experiment then stores the configuration, seeds and results permanently.
                </Empty>
              </div>
            ) : (
              <ul className="divide-y divide-line/60">
                {experiments.slice(0, 5).map((item) => (
                  <li key={item.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2 text-[13px]">
                    <Link to={`/results/${item.id}`} className="font-medium hover:text-accent">
                      {item.name}
                    </Link>
                    <ExperimentStatus experiment={item} />
                    <span className="text-ink-2">
                      <span className="num">
                        {item.finished_runs}/{item.total_runs}
                      </span>{" "}
                      runs
                    </span>
                    <span className="ml-auto text-ink-3">{dateTime(item.created_at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <LatestEvaluation />
        </div>
        <div className="min-w-0 space-y-4">
          <Panel title="Active recording" aside={recording && <Link to="/signals" className="text-accent hover:underline">Open</Link>}>
            {recording ? (
              <Facts
                items={[
                  ["Name", recording.name],
                  ["Origin", recording.origin === "synthetic" ? "Synthetic, generated by a model" : "Measured"],
                  ["Dataset", dataset || "None recorded"],
                  ["Sampling", `${recording.fs} Hz`],
                  ["Duration", seconds(recording.duration_s)],
                  ["Channels", recording.channels.map((item) => item.name).join(", ")],
                  ["Beat annotations", recording.annotations ? recording.annotations.beats.toLocaleString() : "None"],
                ]}
              />
            ) : (
              <p className="text-ink-2">No recording has been imported or generated.</p>
            )}
          </Panel>
          <Panel title="Available in this project">
            <Facts
              items={[
                ["Recordings", recordings.length === 0 ? "0" : `${recordings.length} (${synthetic} synthetic, ${recordings.length - synthetic} measured)`],
                ["Experiments", String(experiments.length)],
                ["Noise models", String(catalogue.noise_models.length)],
                ["Metrics", String(catalogue.metrics.length)],
              ]}
            />
          </Panel>
          <Panel title={`${algorithms.length} algorithms`} aside={<Link to="/documentation/reference" className="text-accent hover:underline">Reference</Link>}>
            <ul className="space-y-2.5 text-[13px]">
              {categories.map((category) => (
                <li key={category}>
                  <h3 className="text-xs text-ink-3">{category}</h3>
                  <p>{algorithms.filter((item) => item.category === category).map((item) => item.name).join(", ")}</p>
                </li>
              ))}
            </ul>
          </Panel>
          <Panel>
            <Details summary="Intended use">
              <p className="text-[13px] text-ink-2">
                CardioSignal is a research and teaching tool. It has not been clinically validated. It does not diagnose, and its quality indicators and processed signals must not guide treatment.
              </p>
            </Details>
          </Panel>
        </div>
      </div>
    </>
  );
}
