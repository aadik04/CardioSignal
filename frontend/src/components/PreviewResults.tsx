import { useMemo, useState } from "react";
import type { Range } from "../charts/Plot";
import { BeatChart, type BeatLine } from "../charts/BeatChart";
import { SpectrumChart, type SpectrumLine } from "../charts/SpectralCharts";
import { methodRole, SERIES } from "../charts/theme";
import { decimationNote, WaveformChart, type WavePanel } from "../charts/WaveformChart";
import type { CompletedMethod, PreviewView, ReferenceRecord, SpectrogramView } from "../types/api";
import { describe, milliseconds, number, PROCESSING_CLASS, seconds } from "../utils/format";
import { ConditionSummary } from "./ConditionSummary";
import { DecisionLog, decisionsOf } from "./DecisionLog";
import { ErrorBreakdown } from "./ErrorBreakdown";
import { MetricTable } from "./MetricTable";
import { SpectrogramGrid } from "./SpectrogramGrid";
import { Checkbox, Details, Facts, Loading, Notice, Panel, Tabs, Tag, Warnings } from "./ui";

export type ResultTab = "waveforms" | "removed" | "errors" | "beat" | "spectra" | "spectrograms" | "adaptation" | "decisions";

const TRACE_NAMES: Record<string, string> = {
  interference_estimate: "estimated interference",
  weight_norm: "norm of the filter weights",
};

/** Colour role of every method, by its position in the full list and not in the visible one. */
export function rolesFor(labels: string[]): Record<string, string> {
  return Object.fromEntries(labels.map((label, index) => [label, methodRole(index)]));
}

function referenceFacts(reference: ReferenceRecord | null): [string, React.ReactNode][] {
  if (!reference) return [];
  return [
    ["Reference", reference.description],
    ...(reference.source ? ([["Source of the reference", reference.source]] as [string, string][]) : []),
    ...(reference.setup ? ([["Setup", reference.setup]] as [string, string][]) : []),
    ...(reference.assumptions?.length ? ([["Assumed", reference.assumptions.join(" ")]] as [string, string][]) : []),
    ...(reference.examination ? ([["Examination", reference.examination.findings.join(" ")]] as [string, string][]) : []),
  ];
}

function MethodNotes({ method, role }: { method: CompletedMethod; role: string }) {
  const kind = PROCESSING_CLASS[method.processing_class];
  return (
    <div className="space-y-3 border-b border-line px-4 py-3 last:border-b-0">
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px]">
        <span aria-hidden className="h-0.5 w-4 rounded" style={{ background: `var(--${role})` }} />
        <span className="font-medium">{method.label}</span>
        <Tag title={kind?.long}>{kind?.short ?? method.processing_class}</Tag>
        {method.uses_privileged_reference && (
          <Tag tone="warning" title="The reference was derived from the injected noise. Real recordings do not offer it.">
            Uses privileged reference
          </Tag>
        )}
        {method.reproduced === true && <Tag tone="accent" title="The recomputed output is bit-identical to the stored run.">Reproduced exactly</Tag>}
        {method.reproduced === false && <Tag tone="warning" title="The recomputed output differs from the stored run.">Differs from stored run</Tag>}
        <span className="text-ink-2">
          Computed in <span className="num">{milliseconds(method.elapsed_s)}</span>
        </span>
        <span className="text-ink-2">
          Settling <span className="num">{number(method.settling_s, 3)} s</span>
        </span>
      </p>
      <Warnings items={method.warnings} />
      <Details summary="Steps and diagnostics">
        <ol className="space-y-3">
          {method.steps.map((step, index) => (
            <li key={index}>
              <p className="mb-1 text-[13px] font-medium">
                {index + 1}. {step.name}
              </p>
              <Facts
                items={[
                  ["Version", step.version],
                  ["Parameters", <span className="num text-xs">{describe(step.parameters) || "none"}</span>],
                  ...referenceFacts(step.reference),
                  // Decisions have a view of their own.
                  ...Object.entries(step.diagnostics).filter(([name]) => name !== "decisions").map(([name, value]): [string, React.ReactNode] => [
                    name.replaceAll("_", " "),
                    <span className="num text-xs">{describe(value)}</span>,
                  ]),
                ]}
              />
            </li>
          ))}
        </ol>
      </Details>
    </div>
  );
}

/** Signals, spectra and metrics of a condition and the methods applied to it. */
export function PreviewResults({ preview, loading, range, onRange, tab, onTab, roles }: {
  preview: PreviewView;
  loading: boolean;
  range: Range | null;
  onRange: (range: Range | null) => void;
  tab: ResultTab;
  onTab: (tab: ResultTab) => void;
  roles: Record<string, string>;
}) {
  const [overlay, setOverlay] = useState(false);
  const [linear, setLinear] = useState(false);
  const { condition } = preview;
  const methods = useMemo(() => preview.methods.filter((method): method is CompletedMethod => method.status === "completed"), [preview]);
  const failed = preview.methods.filter((method) => method.status === "failed");
  const role = (label: string) => roles[label] ?? "s-6";
  const input = condition.noise ? "Noisy input" : "Input";

  const { panels, removed, errors, beats, lines, adaptation, spectrograms } = useMemo(() => {
    const roleOf = (label: string) => roles[label] ?? "s-6";
    const showReference = condition.reference !== null && (condition.noise !== null || condition.reference_kind === "paired_recording");
    const panels: WavePanel[] = [];
    const lines: SpectrumLine[] = [];
    if (showReference && condition.reference && condition.reference_psd) {
      panels.push({ label: "Reference", trace: condition.reference, role: SERIES.reference });
      lines.push({ label: "Reference", f: condition.reference_psd.f, values: condition.reference_psd.p, role: SERIES.reference });
    }
    panels.push({ label: input, trace: condition.signal, role: SERIES.input });
    lines.push({ label: input, f: condition.signal_psd.f, values: condition.signal_psd.p, role: SERIES.input });
    const errors: WavePanel[] = condition.noise ? [{ label: "Injected noise (error of the unprocessed input)", trace: condition.noise.waveform, role: SERIES.noise }] : [];
    const removed: WavePanel[] = [];
    const beats: BeatLine[] = [];
    const adaptation: WavePanel[] = [];
    const spectrograms: { label: string; view: SpectrogramView }[] = [];
    if (showReference && condition.reference_spectrogram) spectrograms.push({ label: "Reference", view: condition.reference_spectrogram });
    if (condition.signal_spectrogram) spectrograms.push({ label: input, view: condition.signal_spectrogram });
    for (const method of methods) {
      panels.push({ label: method.label, trace: method.output, role: roleOf(method.label) });
      lines.push({ label: method.label, f: method.output_psd.f, values: method.output_psd.p, role: roleOf(method.label) });
      removed.push({ label: `${method.label}: input minus output`, trace: method.removed, role: roleOf(method.label) });
      const beat = method.average_beat;
      if (beat) {
        if (beats.length === 0) beats.push({ label: `Reference, median of ${beat.beats} beats`, t: beat.t, y: beat.reference, role: SERIES.reference });
        beats.push({ label: method.label, t: beat.t, y: beat.output, role: roleOf(method.label) });
      }
      if (method.residual) errors.push({ label: `${method.label}: output minus reference`, trace: method.residual, role: roleOf(method.label) });
      if (method.output_spectrogram) spectrograms.push({ label: method.label, view: method.output_spectrogram });
      for (const [name, trace] of Object.entries(method.traces)) {
        const title = TRACE_NAMES[name];
        if (title) adaptation.push({ label: `${method.label}: ${title}`, trace, role: roleOf(method.label), ownScale: name === "weight_norm", axisTitle: name === "weight_norm" ? "Weight norm" : condition.unit === "unknown" ? "Amplitude" : condition.unit });
      }
    }
    return { panels, removed, errors, beats, lines, adaptation, spectrograms };
  }, [condition, methods, roles, input]);

  const tabs: { value: ResultTab; label: string }[] = [
    { value: "waveforms", label: "Waveforms" },
    ...(removed.length > 0 ? [{ value: "removed" as const, label: "Removed" }] : []),
    ...(errors.length > 0 && methods.length > 0 ? [{ value: "errors" as const, label: "Error signals" }] : []),
    ...(beats.length > 0 ? [{ value: "beat" as const, label: "Average beat" }] : []),
    { value: "spectra", label: "Spectra" },
    { value: "spectrograms", label: "Spectrograms" },
    ...(adaptation.length > 0 ? [{ value: "adaptation" as const, label: "Adaptation" }] : []),
    ...(methods.some((method) => decisionsOf(method.steps).length > 0) ? [{ value: "decisions" as const, label: "Decisions" }] : []),
  ];
  const current = tabs.some((item) => item.value === tab) ? tab : "waveforms";
  const note = decimationNote(condition.signal);
  const unit = condition.unit;
  const chart = { segment: condition.segment_s, range, onRange, loading, unit };

  return (
    <div className="space-y-4">
      <Panel>
        <ConditionSummary condition={condition} />
      </Panel>
      {failed.map((method) => (
        <Notice key={method.label} kind="error">
          <span className="font-medium">{method.label}: </span>
          {method.error.message}
        </Notice>
      ))}
      <Panel
        title={<Tabs label="View" value={current} options={tabs} onChange={onTab} />}
        aside={
          current === "waveforms" ? (
            <Checkbox label="Overlay" checked={overlay} onChange={setOverlay} />
          ) : current === "spectra" ? (
            <Checkbox label="Linear scale" checked={linear} onChange={setLinear} />
          ) : null
        }
      >
        {current === "waveforms" && <WaveformChart {...chart} panels={panels} overlay={overlay} beats={condition.beats_s} />}
        {current === "removed" && <WaveformChart {...chart} panels={removed} />}
        {current === "beat" && <BeatChart lines={beats} unit={unit} loading={loading} />}
        {current === "errors" && <WaveformChart {...chart} panels={errors} />}
        {current === "adaptation" && <WaveformChart {...chart} panels={adaptation} />}
        {current === "decisions" && <DecisionLog methods={methods} roles={roles} start={condition.segment_s[0]} />}
        {current === "spectra" && (
          <SpectrumChart
            lines={lines}
            yTitle={unit === "unknown" ? "PSD (1/Hz)" : `PSD (${unit}\u00b2/Hz)`}
            log={!linear}
            maximumFrequency={condition.fs / 2}
            loading={loading}
            height={380}
          />
        )}
        {current === "spectrograms" && (spectrograms.length > 0 ? <SpectrogramGrid items={spectrograms} unit={unit} loading={loading} /> : <Loading>Computing spectrograms</Loading>)}
        {current === "removed" && <p className="mt-2 text-xs text-ink-3">What the method took away. If heartbeats are visible here, it removed part of the ECG or delayed it. This view needs no reference.</p>}
        {current === "beat" && (
          <p className="mt-2 text-xs text-ink-3">
            Median of the normal beats in the evaluation window, each measured from its level just before the QRS complex. A constant delay is removed; its value is the estimated lag. {condition.origin === "synthetic" && "In a synthetic ECG all beats have the same shape, so this shows less variation than real beats have."}
          </p>
        )}
        {current !== "spectra" && current !== "spectrograms" && current !== "beat" && current !== "decisions" && (
          <p className="mt-2 text-xs text-ink-3">
            {note ?? "Every sample is shown."} Drag to zoom, double-click to return to the whole segment.
          </p>
        )}
        {current === "spectra" && <p className="mt-2 text-xs text-ink-3">Welch estimate over the whole segment, {describe(condition.signal_psd.settings)}.</p>}
      </Panel>
      {methods.length > 0 && (
        <>
          <Panel title="Metrics" flush aside={<span>Evaluated from {seconds(condition.segment_s[0] + methods[0]!.evaluation_window_s[0])} to {seconds(condition.segment_s[0] + methods[0]!.evaluation_window_s[1])}. Select a metric for its definition.</span>}>
            <MetricTable
              unit={unit}
              columns={[
                { label: input, values: methods[0]!.input_metrics, role: SERIES.input },
                ...methods.map((method) => ({ label: method.label, values: method.output_metrics, unavailable: method.unavailable, role: role(method.label) })),
              ]}
            />
          </Panel>
          <ErrorBreakdown methods={methods} roles={roles} unit={unit} />
          <Panel title="Processing" flush>
            {methods.map((method) => (
              <MethodNotes key={method.label} method={method} role={role(method.label)} />
            ))}
          </Panel>
        </>
      )}
    </div>
  );
}
