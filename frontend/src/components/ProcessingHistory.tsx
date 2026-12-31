import { useWorkspace } from "../hooks/useWorkspace";
import { api } from "../services/api";
import type { ProcessingRecord, Recording } from "../types/api";
import { dateTime, describe, milliseconds, number, PROCESSING_CLASS, seconds } from "../utils/format";
import { decisionsOf, DecisionTable } from "./DecisionLog";
import { MetricTable } from "./MetricTable";
import { describeNoise } from "./NoiseSummary";
import { Button, Details, DownloadLink, Facts, Notice, Panel, Tag, Warnings } from "./ui";

/** How a filtered recording came about, as stored at the time of filtering. */
export function ProcessingHistory({ recording }: { recording: Recording }) {
  const { recordings, selectRecording, catalogue } = useWorkspace();
  const history = recording.metadata.processing as Partial<ProcessingRecord> | undefined;
  if (!history) return null;
  if (!history.steps || !history.method || !history.selection || !history.evaluation)
    return (
      <Panel title="Processing history">
        <Notice kind="warning">This recording is the output of an algorithm, but its history cannot be read. It is not used as a clean reference.</Notice>
      </Panel>
    );
  const source = recordings.find((item) => item.id === history.source_recording_id);
  const kind = PROCESSING_CLASS[history.processing_class ?? ""];
  const { evaluation, selection } = history;
  const names = Object.fromEntries((catalogue?.noise_models ?? []).map((item) => [item.id, item.name]));
  const unit = recording.channels[0]?.unit ?? "unknown";
  return (
    <Panel title="Processing history" aside={<Tag title={kind?.long}>{kind?.short ?? history.processing_class}</Tag>}>
      <div className="space-y-4">
        <Facts
          items={[
            ["Method", history.method.label],
            [
              "Original recording",
              source ? (
                <span>
                  {source.name}{" "}
                  <Button variant="quiet" onClick={() => selectRecording(source)}>
                    Show
                  </Button>
                </span>
              ) : (
                `${history.source_name}, not in this project`
              ),
            ],
            ["Segment", `${seconds(selection.start_s)} to ${selection.end_s === null ? "the end" : seconds(selection.end_s)}, channel ${selection.channel + 1}`],
            ["Added noise", history.noise ? `${describeNoise(history.noise, names)}, seed ${history.seed}` : "None"],
            ["Processed", dateTime(recording.created_at)],
            ["Software", `CardioSignal ${history.engine_version}, SciPy ${history.environment?.scipy ?? "unknown"}, PyWavelets ${history.environment?.PyWavelets ?? "unknown"}`],
          ]}
        />
        <Warnings items={history.warnings ?? []} />
        {history.steps.map((step, index) => (
          <Details key={index} summary={`Step ${index + 1}: ${step.name}`}>
            <Facts
              items={[
                ["Version", step.version],
                ["Mode", PROCESSING_CLASS[step.processing_class]?.short ?? step.processing_class],
                ["Parameters", <span className="num text-xs">{describe(step.parameters)}</span>],
                ["Computed in", milliseconds(step.elapsed_s)],
                ["Settling", `${number(step.transient_s, 3)} s`],
                ...Object.entries(step.diagnostics).filter(([name]) => name !== "decisions").map(([name, value]): [string, React.ReactNode] => [name.replaceAll("_", " "), <span className="num text-xs">{describe(value)}</span>]),
              ]}
            />
            {decisionsOf([step]).map((record, place) => (
              <div key={place} className="mt-3">
                <DecisionTable record={record} start={0} />
              </div>
            ))}
          </Details>
        ))}
        <Details summary="Evaluation at the time of filtering">
          <div className="space-y-3">
            <p className="text-[13px] text-ink-2">{catalogue?.reference_kinds[evaluation.reference_kind] ?? evaluation.reference_kind}</p>
            <MetricTable
              unit={unit}
              columns={[
                { label: "Input", values: evaluation.input_metrics },
                { label: "Output", values: evaluation.output_metrics, unavailable: evaluation.unavailable },
              ]}
            />
          </div>
        </Details>
        <DownloadLink href={api.metadataUrl(recording.id)}>Metadata (JSON)</DownloadLink>
      </div>
    </Panel>
  );
}
